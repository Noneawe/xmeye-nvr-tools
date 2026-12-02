"""Minimal DVRIP client (XMEye / NetSurveillance recorders, TCP 34567): login, config read/write, file search, day map, playback by name or time
(Claim/Start/Pause/Continue/Locate/speed), download, live view, audio, talk, alarms, status pushes, frame parser.
Behaviour was verified on real recorders (see docs/playback.md and docs/wire-format.md); anything unverified is marked in the docstrings.
Standard library only (ffmpeg is used, if present, for JPEG snapshots)."""
import hashlib, json, re, socket, struct, subprocess, tempfile, threading, time, wave, datetime as dt
from dataclasses import dataclass

HDR = "<BB2xII2xHI"            # head 0xFF, version, sid, seq, msg, payload length
HDR_LEN = struct.calcsize(HDR)
FMT = "%Y-%m-%d %H:%M:%S"
MSG_KEEPALIVE, MSG_KEEPALIVE_REPLY = 1006, 1007
MSG_CONFIG_SET = 1040
MSG_ALARM_SET, MSG_ALARM_INFO, MSG_TIME_QUERY, MSG_TIME_SET = 1500, 1504, 1452, 1450
MSG_MON_START, MSG_MON_CLAIM, MSG_MON_DATA, MSG_SNAP = 1410, 1413, 1412, 1560
MSG_CALENDAR = 1446          # OPSCalendar
MSG_SEARCH_BY_TIME = 1444   # reply 1445 = binary record bitmap (confirmed live)
MSG_UPDATA, MSG_UPDATA_ACK, MSG_UPDATA_STOP, MSG_UPDATA_STOP_ACK = 1610, 1611, 1612, 1613   # OPTUpData subscribe / cancel
STATUS_KINDS = {"record": 1, "online": 2, "title": 3}   # OPTUpData UpLoadDataType; pushes 1616 / 1618 / 1620
MSG_STATUS_WIFI_ELECT = 2054                            # push for UpLoadDataType 8 + SpecificType "wifi/elect"
MSG_TALK_START, MSG_TALK_DATA, MSG_TALK_CLAIM = 1430, 1432, 1434
STREAMS = {"main": "Main", "sub": "Extra1", "third": "Third"}   # OPMonitor StreamType names; "third" is accepted by the NVR (no data on ch2)
MSG_MON_START, MSG_MON_CLAIM, MSG_MON_DATA, MSG_SNAP = 1410, 1413, 1412, 1560
MSG_SEARCH_BY_TIME = 1444   # reply 1445 = binary record bitmap (confirmed live)
MSG_TALK_START, MSG_TALK_DATA, MSG_TALK_CLAIM = 1430, 1432, 1434
MSG_LOGIN, MSG_CONFIG, MSG_PLAY_START, MSG_PLAY_CLAIM, MSG_FILE_QUERY, MSG_PLAY_DATA = 1000, 1042, 1420, 1424, 1440, 1422
RET_NAMES = {100: "OK", 103: "Request not permitted", 106: "Username or password is incorrect",
             119: "No file found", 607: "Configuration does not exist"}  # 103/119/607 seen live; 106 is listed by other clients only
MIN_WINDOW_S = 10  # 5 s windows ended empty on one channel (cause UNKNOWN); 6+ worked


# Event letters of the vendor client's file types: 0 "*" all, 1 "A" alarm, 2 "M" motion/detect, 3 "R" regular,
# 4 "H" manual, 5 "K" key, 6 "V" urgent, 7 "R" original, 17 "P" induction. Names of recordings carry the letter as "[R]" / "[M]" ...
# On the test NVR only R and M occurred; A, H, S, L returned "no file found" (no such recordings, not an error).
EVENT_BITS = {"R": 1, "M": 2, "A": 4, "H": 8, "K": 16, "V": 32, "P": 64}


PUSH_BIT = 128   # extra bit in minute_map for minutes covered by a push alarm (see overlay_alarms); not a file tag


@dataclass
class AlarmEvent:
    channel: int        # 0-based, like OPMonitor/OPFileQuery
    event: str          # e.g. "VideoMotion", "appEventHumanDetectAlarm" (seen on the test NVR)
    status: str         # "Start" | "Stop"
    time: dt.datetime   # device clock (the StartTime field; on Stop it is the stop time)


class DvripError(RuntimeError):
    def __init__(self, ret, what=""):
        self.ret = ret
        super().__init__(f"{what} Ret={ret} ({RET_NAMES.get(ret, 'unknown')})".strip())


def sofia_hash(pw):
    d = hashlib.md5(pw.encode()).digest()
    c = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return "".join(c[(a + b) % 62] for a, b in zip(d[::2], d[1::2]))


def frames(buf):
    """Split a concatenated A/V stream into (type, bytes, datetime-tuple|None). Raises ValueError on garbage/truncation."""
    i = 0
    while i + 8 <= len(buf):
        if buf[i:i + 3] != b"\0\0\1":
            raise ValueError(f"bad prefix at {i}")
        t = buf[i + 3]
        if i + (16 if t in (0xFC, 0xFE) else 8) > len(buf): raise ValueError("truncated frame")
        if t in (0xFC, 0xFE): n = struct.unpack_from("<I", buf, i + 12)[0] + 16
        elif t == 0xFD: n = struct.unpack_from("<I", buf, i + 4)[0] + 8
        elif t in (0xFA, 0xF9): n = struct.unpack_from("<H", buf, i + 6)[0] + 8
        else: raise ValueError(f"unknown type 0x{t:02X} at {i}")
        if i + n > len(buf): raise ValueError("truncated frame")
        ts = None
        if t in (0xFC, 0xFE):
            v = struct.unpack_from("<I", buf, i + 8)[0]
            ts = ((v >> 26) + 2000, (v >> 22) & 15, (v >> 17) & 31, (v >> 12) & 31, (v >> 6) & 63, v & 63)
        yield t, bytes(buf[i:i + n]), ts
        i += n


_MARK = re.compile(rb"\x00\x00\x01[\xfc\xfd\xfe\xfa\xf9]")   # a frame prefix; 0xFx cannot be the first byte of a valid H.26x NAL header


def stream_frames(chunks, resync=False):
    """Chunks of an A/V byte stream (not frame aligned) -> (type, bytes, ts) frames. An incomplete tail waits for more data. Garbage raises
    ValueError, unless resync=True: then bytes are skipped up to the next frame prefix (a download starts mid-frame and ends with 0xFF padding)."""
    buf = bytearray()
    for c in chunks:
        buf += c
        while True:
            n = 0; err = None
            try:
                for t, f, ts in frames(bytes(buf)):
                    n += len(f); yield t, f, ts
            except ValueError as e:
                err = e
            del buf[:n]
            if err is None or "truncated" in str(err): break
            if not resync: raise err
            m = _MARK.search(bytes(buf), 1)
            if m: del buf[:m.start()]
            else: del buf[:-4]; break                 # keep a possible partial prefix at the end


def to_annexb(frs, from_iframe=True):
    """Video payload only (drops audio and the 8/16-byte frame headers) = raw H.264/H.265 Annex-B elementary stream bytes. A cut stream
    (download, trimmed playback) may start with P-frames a decoder cannot use: from_iframe skips them."""
    seen = not from_iframe
    for t, f, _ in frs:
        if t in (0xFC, 0xFE): seen = True; yield f[16:]
        elif t == 0xFD and seen: yield f[8:]


def parse_thumbnail_frames(data):
    """Frames of a thumbnail reply -> [(datetime, jpeg)] (format in Session.thumbnail_pictures). Stops at the first bytes that are not a frame."""
    out, i = [], 0
    while i + 16 <= len(data) and data[i:i + 3] == b"\x00\x00\x01":
        v, n = struct.unpack_from("<II", data, i + 8)
        out.append((dt.datetime(2000 + (v >> 26), v >> 22 & 15, v >> 17 & 31, v >> 12 & 31, v >> 6 & 63, v & 63), data[i + 16:i + 16 + n])); i += 16 + n
    return out


def is_hevc(annexb):
    """True if the first NAL unit looks like H.265 (VPS); the codec of a DVRIP stream is not in the frame header (INFERRED: header bytes unknown)."""
    i = annexb.find(b"\x00\x00\x01")
    return i >= 0 and (annexb[i + 3] >> 1) & 0x3F == 32


def jpeg_from_iframe(frame):
    """Decode ONE I-frame (as yielded by Live.frames/stream_frames) to JPEG bytes with the system `ffmpeg`. Raises RuntimeError without it."""
    body = frame[16:]
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(body); f.flush()
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "hevc" if is_hevc(body) else "h264", "-i", f.name, "-frames:v", "1",
                            "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
    if r.returncode or not r.stdout: raise RuntimeError("ffmpeg could not decode the frame: " + r.stderr.decode(errors="replace")[:200])
    return r.stdout


# ---- audio: frame 0xFA = 00 00 01 FA | codec u8 | rate index u8 | payload length u16 LE | payload (8-byte header) ----
AUDIO_CODECS = {10: "G711U", 14: "G711A"}                      # codes as used by go2rtc and the vendor client; other codes (PCM, ADPCM, G729...) not seen
SAMPLE_RATES = [4000, 8000, 11025, 16000, 20000, 22050, 32000, 44100, 48000]   # 1-based index in header byte 5 (as in go2rtc)


def _alaw(a):
    a ^= 0x55
    t, seg = (a & 0x0F) << 4, (a & 0x70) >> 4
    t = t + 8 if seg == 0 else (t + 0x108) << (seg - 1)
    return t if a & 0x80 else -t


def _ulaw(u):
    u = ~u & 0xFF
    t = (((u & 0x0F) << 3) + 0x84) << ((u & 0x70) >> 4)
    return 0x84 - t if u & 0x80 else t - 0x84


_G711 = {"G711A": struct.pack("<256h", *[_alaw(i) for i in range(256)]), "G711U": struct.pack("<256h", *[_ulaw(i) for i in range(256)])}


def audio_format(frame):
    """(codec name or None, sample rate Hz or None) from an audio frame's header."""
    idx = frame[5]
    return AUDIO_CODECS.get(frame[4]), (SAMPLE_RATES[idx - 1] if 1 <= idx <= len(SAMPLE_RATES) else None)


def audio_pcm(frs):
    """All audio frames of a frame iterator -> (sample rate, mono signed 16-bit little-endian PCM bytes). Only G.711 A/U-law is decoded
    (the only codec seen); ValueError for anything else. Returns (None, b"") when there is no audio. Gaps are not filled (frames are
    concatenated), so the length follows the frames present, not the wall time."""
    rate, out, tbl = None, bytearray(), {k: [v[i:i + 2] for i in range(0, 512, 2)] for k, v in _G711.items()}
    for t, f, _ in frs:
        if t != 0xFA: continue
        codec, r = audio_format(f)
        if codec is None or r is None: raise ValueError(f"unsupported audio codec/rate in frame header: {f[4]}/{f[5]}")
        if rate not in (None, r): raise ValueError("audio sample rate changed inside the stream")
        rate = r; out += b"".join(tbl[codec][b] for b in f[8:])
    return rate, bytes(out)


def write_wav(path, frs):
    """Write the audio of a frame iterator to a mono 16-bit WAV file; returns the duration in seconds (0.0 and no file if no audio)."""
    rate, pcm = audio_pcm(frs)
    if not pcm: return 0.0
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return len(pcm) / 2 / rate


def trim_frames(it, begin, mode="gop"):
    """Cut a frame iterator to `begin`. Only I-frames carry a time, so the cut is GOP-granular (error < one GOP, ~8 s observed).
    mode "gop":     drop everything before the first I-frame with time >= begin (clean start, up to a GOP late).
    mode "preroll": start at the last I-frame with time <= begin (the GOP that contains begin; decodable, up to a GOP early).
    mode None:      pass through."""
    if mode is None:
        yield from it; return
    if mode not in ("gop", "preroll"): raise ValueError(f"unknown trim mode {mode!r}")
    live, held = False, []                   # held = current candidate GOP (preroll)
    for t, f, ts in it:
        if live:
            yield t, f, ts; continue
        if ts is not None:                   # new I-frame
            at = dt.datetime(*ts)
            if mode == "gop" and at >= begin:
                live = True
            elif mode == "preroll":
                if at > begin:
                    live = True; yield from held; held = []
                else:
                    held = []                # earlier GOP is superseded
            if not live and mode == "gop": continue
            if mode == "preroll" and not live: held.append((t, f, ts)); continue
        elif mode == "gop" or not held:      # P/audio before any usable I-frame
            continue
        else:
            held.append((t, f, ts)); continue
        yield t, f, ts
    yield from held                          # preroll: stream ended inside the begin GOP


@dataclass
class RecFile:
    name: str
    begin: dt.datetime
    end: dt.datetime
    length: int   # raw FileLength; unit not verified (probably KB)

    @property
    def kind(self):
        """Event letter from the file name tag, e.g. "R" or "M"; None if the name has none."""
        m = re.search(r"\[([A-Z])\]", self.name)
        return m.group(1) if m else None


class Session:
    """One TCP connection. Playback allows ONE Claim per session (second one -> Ret 103)."""

    def __init__(self, host, port, user, password, timeout=10.0, keepalive=None):
        """keepalive: seconds between KeepAlive (1006) messages sent from a background thread, None = off.
        Not needed for a 900 s pause on the test NVR (CONFIRMED), but idle NAT/firewalls may drop the TCP session."""
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sid, self.seq = 0, 0
        self._lock, self._stop, self.keepalive_error = threading.Lock(), threading.Event(), None
        self.send(MSG_LOGIN, {"EncryptType": "MD5", "LoginType": "DVRIP-Web", "PassWord": sofia_hash(password), "UserName": user})
        r = self.recv_json()
        if str(r.get("Ret")) != "100":
            self.close(); raise DvripError(int(r.get("Ret", -1)), "login")
        self.sid = int(r["SessionID"], 16)
        self.alive_interval = r.get("AliveInterval")             # 21 on the test NVR; informational
        if keepalive:
            threading.Thread(target=self._keepalive_loop, args=(keepalive,), daemon=True).start()

    def _keepalive_loop(self, every):
        while not self._stop.wait(every):
            try:
                self.send(MSG_KEEPALIVE, {"Name": "KeepAlive", "SessionID": self.sid_str})
            except OSError as e:                                  # socket closed: stop quietly, expose the reason
                self.keepalive_error = e; return

    @property
    def sid_str(self):
        return f"0x{self.sid:08X}"

    def close(self):
        self._stop.set()
        self.sock.close()

    __enter__ = lambda self: self
    __exit__ = lambda self, *a: self.close()

    def _exact(self, n):
        out = bytearray()
        while len(out) < n:
            c = self.sock.recv(n - len(out))
            if not c: raise ConnectionError("closed by device")
            out += c
        return bytes(out)

    def send(self, msg, payload, channel=0):
        """`channel` goes into header byte 12 (the "total packets" slot). The device reads the channel of by-time playback (1424 Claim and
        1420 Start) from THERE, not from the JSON; the vendor client also puts the channel there for live Start/Stop (1410)."""
        body = json.dumps(payload).encode() + b"\x0a\x00"
        with self._lock:                                          # keepalive thread shares the socket
            self.sock.sendall(struct.pack("<BB2xIIBBHI", 0xFF, 0, self.sid, self.seq, channel, 0, msg, len(body)) + body)
            self.seq += 1

    def recv(self):
        """-> (msg_id, payload bytes). KeepAlive replies (1007) are swallowed."""
        while True:
            _, _, _, _, msg, n = struct.unpack(HDR, self._exact(HDR_LEN))
            body = self._exact(n) if n else b""
            if msg != MSG_KEEPALIVE_REPLY: return msg, body

    def recv_json(self):
        _, body = self.recv()
        return json.loads(body.rstrip(b"\x00\x0a").decode(errors="replace")) if body else {}

    def config(self, name):
        """Read a named config (msg 1042). Raises DvripError (e.g. 607)."""
        self.send(MSG_CONFIG, {"Name": name, "SessionID": self.sid_str})
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), name)
        return r.get(name)

    def ext_record(self, channel=None):
        """Sub-stream (extra stream) record settings: config group `ExtRecord` (msg 1042 read). Same shape
        as `Record`: per channel {Mask, PacketLength, PreRecord, RecordMode, Redundancy, TimeSection}. `RecordMode` "ClosedRecord" = sub-stream not
        recorded, "ConfigRecord" = recorded by schedule. Returns the list for all channels, or one channel's dict (0-based). READ ONLY: no write is
        offered (the vendor PC client writes `Record` and `ExtRecord` together). CONFIRMED on two recorders: the channels with ConfigRecord are
        exactly the ones with sub-stream files (OPFileQuery stream mask 0x1)."""
        r = self.config("ExtRecord")
        return r if channel is None else r[channel]

    EXT_RECORD_MODES = ("ClosedRecord", "ConfigRecord")      # only the values seen on real devices; "ManualRecord" is not accepted

    def set_ext_record_mode(self, channel, mode, apply=False):
        """WRITE (only with apply=True): set `RecordMode` of ONE channel (0-based) in `ExtRecord`, i.e. turn sub-stream recording off/on by schedule.
        Like the vendor PC client, the whole list is read, one field changed and the whole list written (msg 1040). Safety: default is a DRY RUN (nothing is sent,
        the would-be list is returned); the channel and the mode are validated; after the write the group is read back and compared - if anything
        differs from the intent the old list is written back and RuntimeError is raised. Writing the mode a channel already has is a no-op
        write (use it first to test). Only RecordMode is changed: schedule (`Mask`, `TimeSection`) stays as it is, so a channel set to
        ConfigRecord records the sub-stream whenever its schedule says so. Confirmed on the first NVR (sub-stream files appear); on the second DVR the write is accepted but no sub-stream is recorded, so check `list_files(..., stream_mask="0x00000001")` afterwards."""
        if mode not in self.EXT_RECORD_MODES: raise ValueError(f"mode must be one of {self.EXT_RECORD_MODES}")
        old = self.config("ExtRecord")
        if not isinstance(old, list) or not 0 <= channel < len(old): raise ValueError(f"channel {channel} not in ExtRecord ({len(old) if isinstance(old, list) else 0} channels)")
        new = [dict(c) for c in old]; new[channel]["RecordMode"] = mode
        if not apply: return new
        self.set_config("ExtRecord", new)
        if self.config("ExtRecord") != new:
            self.set_config("ExtRecord", old)
            raise RuntimeError("ExtRecord read-back differs from the intended value; the previous list was written back")
        return new

    def snapshot(self, channel, stream="main", method="live", timeout=10.0):
        """JPEG bytes of a channel's current picture (channel 0-based).
        method "live" (default): decode the first live I-frame with the system `ffmpeg` (RuntimeError without it); needs a few seconds (one GOP).
        method "opsnap": the device's own OPSNAP (msg 1560, reply 1561; header bytes 12/13 = total/current chunk). UNRELIABLE on the test NVR:
        two successes, then Ret 108 after 6 s on ch0 and no reply on ch1/ch9 until the device closed the connection after ~39 s; the owner's
        other NVR always answers 108. `timeout` limits each wait so it cannot hang; DvripError / TimeoutError / ConnectionError then."""
        if method == "live":
            with Live(self, channel, stream) as lv:
                return jpeg_from_iframe(next(f for t, f, _ in lv.frames() if t in (0xFC, 0xFE)))
        old = self.sock.gettimeout(); self.sock.settimeout(timeout)
        try:
            self.send(MSG_SNAP, {"Name": "OPSNAP", "SessionID": self.sid_str, "OPSNAP": {"Channel": channel}})
            data = bytearray()
            while True:
                _, _, _, _, total, cur, msg, n = struct.unpack("<BB2xIIBBHI", self._exact(HDR_LEN))
                body = self._exact(n) if n else b""
                if msg == MSG_KEEPALIVE_REPLY: continue
                if body[:1] == b"{":                                       # JSON instead of a picture: an error reply
                    raise DvripError(int(json.loads(body.rstrip(b"\x00\x0a").decode(errors="replace")).get("Ret", -1)), "OPSNAP")
                data += body
                if data.endswith(b"\xff\xd9") and (total <= 1 or cur + 1 >= total): return bytes(data)
                if not body: raise ConnectionError("empty snapshot chunk")
        finally:
            self.sock.settimeout(old)

    def device_time(self):
        """Device clock (msg 1452 OPTimeQuery). Alarm and file times use this clock; compare with datetime.now() for the offset."""
        self.send(MSG_TIME_QUERY, {"Name": "OPTimeQuery", "SessionID": self.sid_str})
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "OPTimeQuery")
        return dt.datetime.strptime(r["OPTimeQuery"], FMT)

    def set_device_time(self, when):
        """WRITE the device clock (msg 1450 `OPTimeSetting`, value "YYYY-MM-DD HH:MM:SS" in the device's local time), as the vendor phone app's
        "sync time" button does with the phone's local time. Verified on an NVR (a +383 s set worked). Changing the clock shifts the timestamps of new recordings; use deliberately."""
        self.send(MSG_TIME_SET, {"Name": "OPTimeSetting", "SessionID": self.sid_str, "OPTimeSetting": when.strftime(FMT)})
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "OPTimeSetting")

    def subscribe_alarms(self):
        """Ask the device to push AlarmInfo (1504) on this connection (msg 1500 with empty Name). Use a dedicated Session for it."""
        self.send(MSG_ALARM_SET, {"Name": "", "SessionID": self.sid_str})
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "AlarmSet")

    def next_alarm(self, timeout=5.0):
        """Next AlarmEvent or None after `timeout` s. Other messages are skipped. The socket timeout is changed."""
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0: return None
            self.sock.settimeout(left)
            try: m, body = self.recv()
            except (TimeoutError, socket.timeout): return None
            if m != MSG_ALARM_INFO: continue
            try:
                i = json.loads(body.rstrip(b"\x00\x0a").decode(errors="replace"))["AlarmInfo"]
                return AlarmEvent(int(i["Channel"]), str(i["Event"]), str(i["Status"]), dt.datetime.strptime(i["StartTime"], FMT))
            except (KeyError, ValueError): continue                # unknown payload: ignore

    def subscribe_status(self, kind):
        """Subscribe to device status pushes on this connection (msg 1610 OPTUpData; CONFIRMED on the test NVR).
        kind: "record" (1616 Status.RecordState), "online" (1618 Status.DigitChn), "title" (1620 Status.TitleName) or "wifi" (2054, Wi-Fi + battery).
        The device pushes one message per channel now and again on every change. Use next_status() to read; keep a KeepAlive running."""
        body = {"UpLoadDataType": 8, "SpecificType": "wifi/elect"} if kind == "wifi" else {"UpLoadDataType": STATUS_KINDS[kind]}
        self.send(MSG_UPDATA, {"Name": "OPTUpData", "SessionID": self.sid_str, "OPTUpData": body})
        while True:
            m, r = self.recv()
            if m == MSG_UPDATA_ACK: break
        ret = json.loads(r.rstrip(b"\x00\x0a")).get("Ret")
        if str(ret) != "100": raise DvripError(int(ret), "OPTUpData")

    def unsubscribe_status(self, kind):
        """Cancel subscribe_status (msg 1612, ack 1613; CONFIRMED: no pushes afterwards). Pushes already in flight are dropped."""
        body = {"UpLoadDataType": 8, "SpecificType": "wifi/elect"} if kind == "wifi" else {"UpLoadDataType": STATUS_KINDS[kind]}
        self.send(MSG_UPDATA_STOP, {"Name": "OPTUpData", "SessionID": self.sid_str, "OPTUpData": body})
        while self.recv()[0] != MSG_UPDATA_STOP_ACK: pass

    def next_status(self, timeout=5.0):
        """Next status push as (name, value) or None after `timeout` s: ("Status.RecordState", {"Channel": 0, "RecordState": 1}) etc.;
        for 2054 name is "Remote" and value the list of per-channel dicts. Other messages are skipped. The socket timeout is changed."""
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0: return None
            self.sock.settimeout(left)
            try: m, body = self.recv()
            except (TimeoutError, socket.timeout): return None
            if m not in (1616, 1618, 1620, MSG_STATUS_WIFI_ELECT): continue
            try:
                j = json.loads(body.rstrip(b"\x00\x0a").decode(errors="replace"))
                name = j.get("Name") or "Remote"
                return name, j[name]
            except (KeyError, ValueError): continue

    def status(self, kind, settle=1.0, timeout=5.0):
        """One-shot read: subscribe, collect the initial pushes until `settle` s of silence (or `timeout`), unsubscribe.
        Returns {channel: value dict} for record/online/title, or the list of per-channel dicts for "wifi"."""
        self.subscribe_status(kind)
        out, end = {}, time.time() + timeout
        while time.time() < end:
            r = self.next_status(min(settle, max(end - time.time(), 0.01)))
            if r is None: break
            name, v = r
            if name == "Remote": out.setdefault("Remote", []).extend(v)
            else: out[v["Channel"]] = v
        self.unsubscribe_status(kind)
        return out.get("Remote", []) if kind == "wifi" else out

    def thumbnails(self, channel, begin, end, count=1, kind="*", timeout=5.0):
        """Ask for recording thumbnails (msg 2038 OPBreviaryPic; see docs/live-and-media.md).
        kind "*" = all types, or event letters such as "R"/"M". Returns the reply Ret (100 = accepted). The picture stream that should follow is
        UNDECODED and never arrived on the test NVR (it answers Ret 109), so no pictures are returned.
        Raises TimeoutError if the device does not answer."""
        self.send(2038, {"Name": "OPBreviaryPic", "SessionID": self.sid_str, "OPBreviaryPic": {"Channel": channel, "NumJpg": count, "Type": kind,
                  "StartTime": begin.strftime(FMT), "EndTime": end.strftime(FMT)}})
        self.sock.settimeout(timeout)
        while True:
            m, r = self.recv()
            if m != 2039: continue
            try: return int(json.loads(r.rstrip(b"\x00\x0a")).get("Ret", -1))
            except ValueError:                       # a device that returns pictures (see thumbnail_pictures): drain them, report "accepted"
                while r: m, r = self.recv()
                return 100

    def thumbnail_pictures(self, channel, begin, end, count=3, kind="*", timeout=5.0):
        """Recording thumbnails as [(datetime, jpeg_bytes)] (msg 2038 OPBreviaryPic). CONFIRMED on the second DVR (analog cameras, H.264): the
        device answers with several msg-2039 messages whose payloads together are a series of frames and then an empty 2039 message. Frame =
        16-byte header `00 00 01 FE | 02 40 00 00 | time u32 LE (XM packed: sec 6 bits, min 6, hour 5, day 5, month 4, year-2000 6) | length u32 LE`
        followed by a JPEG (352x288 there). The pictures start at the beginning of the window, one per `Snap.Breviary.BreviaryInteSec` (30 s),
        at most `count`. The first NVR answers Ret 109 (no pictures): DvripError(109) is raised. Read only."""
        self.send(2038, {"Name": "OPBreviaryPic", "SessionID": self.sid_str, "OPBreviaryPic": {"Channel": channel, "NumJpg": count, "Type": kind,
                  "StartTime": begin.strftime(FMT), "EndTime": end.strftime(FMT)}})
        self.sock.settimeout(timeout); data = b""
        while True:
            m, r = self.recv()
            if m != 2039: continue
            if not r: break
            if not data and r[:1] == b"{":
                ret = int(json.loads(r.rstrip(b"\x00\x0a")).get("Ret", -1))
                if ret != 100: raise DvripError(ret, "OPBreviaryPic")
                continue
            data += r
        return parse_thumbnail_frames(data)

    def _query(self, msg, payload, name):
        """One request, first reply as dict; DvripError unless Ret == 100. Read-only helper for the calls below."""
        self.send(msg, dict(payload, SessionID=self.sid_str))
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), name)
        return r

    def device_information(self):
        """Disk space and per-channel record state (msg 2088 DeviceInformation; the vendor PC client polls it every 30 s). Returns the inner dict:
        ConnectNum, HardDisk[{IsCurrent, RemainSpace, TotalSpace}], HardDiskNum, RecordState[bool per channel], Version. CONFIRMED on the test NVR."""
        return self._query(2088, {"Name": "DeviceInformation"}, "DeviceInformation")["DeviceInformation"]

    def storage_info(self):
        """Disk models and partitions (msg 1020 with Name StorageInfo). CONFIRMED (keys: ModelNumber, PartNumber, Partition[4], PlysicalNo, SerialNumber)."""
        return self._query(1020, {"Name": "StorageInfo"}, "StorageInfo")["StorageInfo"]

    def online_users(self):
        """Who is logged in (msg 2280 -> 2281): list of {loginType, usrAddress, usrName}. CONFIRMED."""
        return self._query(2280, {"Name": "OPOnlineUsrList"}, "OPOnlineUsrList")["OPOnlineUsrList"]["usrList"]

    def calendar(self, channel, year, month, event="*", ftype="h264"):
        """Days of a month with recordings (msg 1446 OPSCalendar) -> sorted list of day numbers. Mask bit 0 = day 1 (CONFIRMED on Nov/Oct 2026).
        Edge case: a day whose only recording starts late (the disk's first day) can be set in the mask while the file query lists nothing for it."""
        m = self._query(MSG_CALENDAR, {"Name": "OPSCalendar", "OPSCalendar": {"Event": event, "FileType": ftype, "Month": month, "Year": year,
                        "Channel": channel}}, "OPSCalendar")["OPSCalendar"]["Mask"]
        return [d + 1 for d in range(31) if m >> d & 1]

    def logs(self, begin, end, kind="LogAll", max_pages=4):
        """Device log entries (msg 1442 OPLogQuery), pages of 128 via LogPosition. Each entry: {Data, Position, Time, Type, User}. CONFIRMED.
        `kind` is one of the vendor's filters LogAll, LogSystem, LogConfig, LogStorage, LogAlarm, LogRecord, LogAccount, LogFile; on the test NVR only LogAll and LogAccount returned entries (it logs only LogIn/LogOut).
        Entries contain user names and addresses: treat as sensitive. `max_pages` bounds the work; the device stopped at 2048 entries per window."""
        out, pos = [], 0
        for _ in range(max_pages):
            r = self._query(1442, {"Name": "OPLogQuery", "OPLogQuery": {"BeginTime": begin.strftime(FMT), "EndTime": end.strftime(FMT),
                            "LogPosition": pos, "Type": kind}}, "OPLogQuery")
            page = r.get("OPLogQuery") or []
            out += page
            if len(page) < 128: break
            pos = page[-1]["Position"] + 1
        return out

    def record_bitmap(self, channel, day, event="*", ftype="h264"):
        """The device's own per-minute recording map of one day (the source the vendor phone app draws its timeline from): msg 1444 with the "search by time" JSON
        (LowChannel = 1 << channel), reply 1445 = binary: u32 channel count, then per channel u32 channel index + 720 bytes = 1440 four-bit
        values, LOW nibble = even minute, HIGH nibble = odd minute. Returns a list of 1440 ints 0..15 (0 = nothing recorded; bit 0 = regular,
        bit 1 = event/motion, other bits UNKNOWN). Compare minute_map(), built from the file list.
        Relation to the file list (read-only check, channel 1, one day; docs/playback.md): bit 0 is set exactly for minutes covered
        by a file of ANY kind (R or M), so compare it with `kind in (R, M)`, not with minute_map's "regular" bit. Bit 1 is never set outside M files and is
        always set in the first minute of an M file, but not in every later minute of it: the file's END minute is not marked (see device_minute_map(), which
        reproduces this map from the file list with 0 mismatches on the test NVR)."""
        d0 = dt.datetime.combine(day, dt.time()); d1 = d0 + dt.timedelta(days=1) - dt.timedelta(seconds=1)
        self.send(MSG_SEARCH_BY_TIME, {"Name": "OPFileQuery", "SessionID": self.sid_str, "OPFileQuery": {
            "BeginTime": d0.strftime(FMT), "EndTime": d1.strftime(FMT), "HighChannel": 0, "LowChannel": 1 << channel,
            "HighStreamType": "0x00000000", "LowStreamType": "0x00000000", "Sync": 0, "Type": ftype, "Event": event}})
        m, body = self.recv()
        if body[:1] == b"{": raise DvripError(int(json.loads(body.rstrip(b"\x00\x0a").decode(errors="replace")).get("Ret", -1)), "search by time")
        # a channel with no recording in the window is answered with an EMPTY body (the code path of Ret 119, docs/playback.md)
        if len(body) < 4: raise DvripError(119, "search by time")
        n = struct.unpack_from("<I", body, 0)[0]
        for i in range(n):
            ch = struct.unpack_from("<I", body, 4 + i * 724)[0]
            if ch == channel:
                raw = body[8 + i * 724: 8 + i * 724 + 720]
                return [v for b in raw for v in (b & 15, b >> 4)]
        raise DvripError(-1, "channel not in the bitmap reply")

    def set_config(self, name, value):
        """WRITE a named config (msg 1040): `{"Name": n, "SessionID": .., n: value}`. Changes the device; read the old value first and keep
        the full object (send back every field, change only what you mean to). Raises DvripError on Ret != 100. Verified live (see docs/configuration.md)."""
        self.send(MSG_CONFIG_SET, {"Name": name, "SessionID": self.sid_str, name: value})
        r = self.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), name)

    def list_files(self, channel, begin, end, stream_mask="0x00000000", ftype="h264", event="*"):
        """Recorded files overlapping [begin, end]; channel 0-based. Pages by re-querying from the last BeginTime
        when a reply has 64 items (page size 64, see docs/playback.md)."""
        out, seen, cur = [], set(), begin
        while True:
            self.send(MSG_FILE_QUERY, {"Name": "OPFileQuery", "SessionID": self.sid_str, "OPFileQuery": {
                "BeginTime": cur.strftime(FMT), "EndTime": end.strftime(FMT), "Channel": channel,
                "DriverTypeMask": "0x0000FFFF", "Event": event, "StreamType": stream_mask, "Type": ftype}})
            r = self.recv_json(); ret = int(r.get("Ret", -1))
            if ret == 119: break                                 # no file found
            if ret != 100: raise DvripError(ret, "OPFileQuery")
            items = r.get("OPFileQuery", [])
            new = [f for f in items if f["FileName"] not in seen]
            seen.update(f["FileName"] for f in new)
            out += [RecFile(f["FileName"], dt.datetime.strptime(f["BeginTime"], FMT), dt.datetime.strptime(f["EndTime"], FMT),
                            int(f["FileLength"], 16)) for f in new]
            if len(items) < 64 or not new: break
            cur = dt.datetime.strptime(items[-1]["BeginTime"], FMT)
        return out


def device_minute_map(files, day):
    """Rebuild the device's own per-minute map (Session.record_bitmap) from a file list. The rule was read from the NVR firmware and checked
    on 7 channels of the test NVR with 0 mismatching minutes (docs/playback.md): a file marks the minutes
    [begin minute, end minute) - the end minute itself is NOT marked, except for a file that starts and ends inside one minute (marked when its
    end second is later than its begin second); files of 2 s or less and files of 2 hours or more are ignored; value per file kind: R = 1,
    M = 3 (kinds other than R and M are not covered, their values were not observed). Values are OR-ed. -> list of 1440 ints."""
    out = [0] * 1440
    for f in files:
        dur = (f.end - f.begin).total_seconds()
        if dur <= 2 or dur >= 7201: continue
        v = {"R": 1, "M": 3}.get(f.kind, 0)
        b = f.begin.hour * 60 + f.begin.minute; e = f.end.hour * 60 + f.end.minute
        if f.end.date() > f.begin.date() or (e < b and e == 0): e = 1440
        for m in (range(b, e) if e > b else ([b] if e == b and f.end.second > f.begin.second else [])):
            if m < 1440: out[m] |= v
    return out


def minute_map(files, day):
    """Timeline of one day as the vendor phone app draws it: 1440 ints (one per minute), each a bitmask of EVENT_BITS for the files covering that minute
    (0 = nothing recorded). The per-minute map can also be read from the device with `record_bitmap` (one request).
    A minute counts when a file overlaps any part of it. Note: the "regular" bit is set only by R files, so minutes covered only by M files look
    unrecorded; the device's own map (Session.record_bitmap) marks them as recorded (bit 0) and sets its motion bit only in the first minute of an
    M file and in some of the following ones (docs/playback.md)."""
    d0 = dt.datetime.combine(day, dt.time())
    out = [0] * 1440
    for f in files:
        bit = EVENT_BITS.get(f.kind, 0)
        a = max(0, int((f.begin - d0).total_seconds() // 60))
        z = min(1439, int((f.end - d0 - dt.timedelta(seconds=1)).total_seconds() // 60))
        for m in range(a, z + 1): out[m] |= bit
    return out


def link_alarms(events, files_by_channel, slack=2):
    """Pair each Start alarm with the recording that covers its time on the same channel.
    files_by_channel: {channel: [RecFile]}. Returns [(event, RecFile|None)] preferring an [M] file, else any file covering the time.
    `slack` seconds: an [M] file may begin up to `slack` s AFTER the alarm Start (seen on the test NVR: the [R] file closes at the
    alarm second and the [M] file starts at the same or the next second). None = no recording covers that moment (list stale?)."""
    pad = dt.timedelta(seconds=slack)
    out = []
    for ev in events:
        if ev.status != "Start": continue
        cover = [f for f in files_by_channel.get(ev.channel, []) if f.begin - pad <= ev.time < f.end]
        out.append((ev, next((f for f in cover if f.kind == "M"), cover[0] if cover else None)))
    return out


def overlay_alarms(minutes, events, day):
    """Set PUSH_BIT in a minute_map for the span of each alarm (Start to the matching Stop of the same channel+event; an unmatched
    Start marks its own minute). Events are processed in the given order."""
    d0 = dt.datetime.combine(day, dt.time()); open_ = {}
    def mark(a, z):
        for m in range(max(0, int((a - d0).total_seconds() // 60)), min(1439, int((z - d0).total_seconds() // 60)) + 1): minutes[m] |= PUSH_BIT
    for ev in events:
        k = (ev.channel, ev.event)
        if ev.status == "Start": open_[k] = ev.time
        elif k in open_: mark(open_.pop(k), ev.time)
    for t in open_.values(): mark(t, t)
    return minutes


@dataclass
class DayTimeline:
    channel: int
    day: dt.date
    files: list      # [RecFile] overlapping the day, ordered by begin
    minutes: list    # 1440 ints: EVENT_BITS of the files covering each minute, plus PUSH_BIT where a push alarm was active
    alarms: list     # [AlarmEvent] of this channel and day, in the order given
    links: list      # [(AlarmEvent Start, RecFile|None)] from link_alarms
    motion: list     # [(RecFile [M], [AlarmEvent Start linked to it])] in time order: the "events" row of the timeline

    @property
    def recorded_minutes(self):
        return sum(1 for v in self.minutes if v & 127)


def day_timeline(session, channel, day, alarms=(), slack=2):
    """One channel, one day, everything in one object: file list (paged), minute bitmap with push alarms overlaid, alarm-to-file links and
    the list of [M] recordings with the alarms that caused them. `alarms` are AlarmEvent objects you collected (see Session.next_alarm);
    only those of this channel and day are used. Call again after an alarm ends: the last [M] file grows while it is recording."""
    d0 = dt.datetime.combine(day, dt.time()); d1 = d0 + dt.timedelta(days=1)
    files = sorted((f for f in session.list_files(channel, d0, d1 - dt.timedelta(seconds=1)) if f.end > d0 and f.begin < d1), key=lambda f: f.begin)
    mine = [a for a in alarms if a.channel == channel and d0 <= a.time < d1]
    minutes = minute_map(files, day); overlay_alarms(minutes, mine, day)
    links = link_alarms(mine, {channel: files}, slack)
    by_file = {}
    for ev, f in links:
        if f is not None: by_file.setdefault(f.name, []).append(ev)
    motion = [(f, by_file.get(f.name, [])) for f in files if f.kind == "M"]
    return DayTimeline(channel, day, files, minutes, mine, links, motion)


class Playback:
    """ByName playback of one file window on a fresh Session. start()/pause()/resume()/stop() send no reply."""

    def __init__(self, session, rec, begin, end):
        if begin < rec.begin: begin = rec.begin                  # outside the file -> Ret 100 but empty stream
        end = min(max(end, begin + dt.timedelta(seconds=MIN_WINDOW_S)), rec.end)
        if begin >= rec.end: raise ValueError("window outside file")
        self.s, self.rec, self.begin, self.end = session, rec, begin, end
        self.par = {"PlayMode": "ByName", "FileName": rec.name, "StreamType": 0, "Value": 0, "TransMode": "TCP"}

    def _act(self, msg, act, par=None):
        self.s.send(msg, {"Name": "OPPlayBack", "SessionID": self.s.sid_str, "OPPlayBack": {
            "Action": act, "Parameter": par or self.par, "StartTime": self.begin.strftime(FMT), "EndTime": self.end.strftime(FMT)}})

    def claim(self):
        self._act(MSG_PLAY_CLAIM, "Claim")
        r = self.s.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "Claim")

    def start(self):
        self._act(MSG_PLAY_START, "Start")

    def pause(self):
        self._act(MSG_PLAY_START, "Pause")

    def resume(self):      # "Continue"; "Resume" is NOT accepted by the device
        self._act(MSG_PLAY_START, "Continue")

    def locate(self, when):
        """Seek inside the same session and file: Action "Locate" with a new StartTime (no new Claim, no new connection).
        The stream then restarts at the keyframe at/just before `when` (observed -8..0 s). Backward and forward both work."""
        if not self.rec.begin <= when < self.rec.end: raise ValueError("outside file")
        self.begin = when
        self._act(MSG_PLAY_START, "Locate")

    def speed(self, level):
        """Playback speed, level > 0 -> Action Fast, level <= 0 -> Action Slow,
        Parameter.Value = |level| for -4..4. The vendor app offers -3..3; 0 = normal speed (Slow, Value 0;
        `Continue` does NOT undo Slow). Measured on a low-bitrate channel of the test NVR (ch6): Fast 1..4 = 2.0x, 3.3x, 5.1x, 11x; Slow 1..4 = 0.5x, 0.33x, 0.25x, 0.2x (not the UI labels; high-bitrate channels are capped by bandwidth)."""
        if not -4 <= level <= 4: raise ValueError("level must be -4..4 (larger values were ignored by the device)")
        self._act(MSG_PLAY_START, "Fast" if level > 0 else "Slow", {**self.par, "Value": abs(level)})

    def stop(self):
        self._act(MSG_PLAY_START, "Stop", {**self.par, "Channel": 0})

    def chunks(self):
        """Raw 1422 payloads until the zero-length end message."""
        while True:
            msg, body = self.s.recv()
            if not body: return
            if msg == MSG_PLAY_DATA: yield body

    def frames(self, trim=None):
        """Parsed frames; trim None|"gop"|"preroll" relative to self.begin (see trim_frames)."""
        return trim_frames(self._frames(), self.begin, trim)

    def _frames(self):
        return stream_frames(self.chunks())


class Live:
    """Live view of one channel (OPMonitor): Claim (1413) + Start (1410), data = messages 1412; the frames are the same format as playback.
    stream "main" | "sub". Several Live objects need several Sessions (one OPMonitor per channel/stream per Session was assumed, not tested).
    Use as a context manager: leaving it sends Stop. Unread stream data stays queued on the socket, so use a fresh Session for other commands afterwards."""

    def __init__(self, session, channel, stream="main"):
        self.s, self.channel, self.stream = session, channel, stream
        self.par = {"Channel": channel, "CombinMode": "NONE", "StreamType": STREAMS[stream], "TransMode": "TCP"}
        self.started = False

    def _act(self, msg, act):
        self.s.send(msg, {"Name": "OPMonitor", "SessionID": self.s.sid_str, "OPMonitor": {"Action": act, "Parameter": self.par}})

    def __enter__(self):
        self._act(MSG_MON_CLAIM, "Claim")
        r = self.s.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "OPMonitor Claim")
        self._act(MSG_MON_START, "Start"); self.started = True
        return self

    def __exit__(self, *a):
        if self.started:
            try: self._act(MSG_MON_START, "Stop")
            except OSError: pass

    def chunks(self):
        while True:
            msg, body = self.s.recv()
            if msg == MSG_MON_DATA and body: yield body

    def frames(self):
        """Endless generator of (type, bytes, ts); ts is set on I-frames (device clock)."""
        return stream_frames(self.chunks())


class Talk:
    """Send audio to the device's speaker (OPTalk): Claim 1434, Start 1430, data 1432. G.711 A-law, 8 kHz, 320-byte frames.
    Verified on the test NVR at protocol level only (2026-11-05): Claim -> Ret 100, Start and 320-byte data frames accepted for every online
    channel with channel=n; the device streams audio back in messages 1433 (same 8-byte 0xFA frames, G.711A 8 kHz). Whether any sound came
    out of a speaker is NOT known (see docs/live-and-media.md). The data frame format is the one go2rtc uses."""
    FRAME = 320

    def __init__(self, session, codec="G711A", channel=None):
        """channel=None talks to the NVR itself; channel=n (0-based) sends to that camera through the NVR (the vendor app adds "Channel" to the
        OPTalk object only in this 'across IPC' mode; the NVR advertises it per channel as SupportIPCTalk in ChannelSystemFunction)."""
        self.s, self.codec, self.channel = session, codec, channel
        self.fmt = {"BitRate": 0, "EncodeType": "G711_ALAW" if codec == "G711A" else "G711_ULAW", "SampleBit": 8, "SampleRate": 8}
        self.rest = b""

    def _act(self, msg, act):
        o = {"Action": act, "AudioFormat": self.fmt}
        if self.channel is not None: o["Channel"] = self.channel
        self.s.send(msg, {"Name": "OPTalk", "SessionID": self.s.sid_str, "OPTalk": o})

    def __enter__(self):
        self._act(MSG_TALK_CLAIM, "Claim")
        r = self.s.recv_json()
        if str(r.get("Ret")) != "100": raise DvripError(int(r.get("Ret", -1)), "OPTalk Claim")
        self._act(MSG_TALK_START, "Start")
        return self

    def __exit__(self, *a):
        try: self._act(MSG_TALK_START, "Stop")
        except OSError: pass

    def send(self, g711):
        """Queue already-encoded G.711 bytes; every full 320 bytes go out as one frame (~40 ms). Make them with e.g.
        `ffmpeg -i in.wav -ar 8000 -ac 1 -f alaw out.raw`. A shorter rest is kept for the next call."""
        data = self.rest + g711; code = 14 if self.codec == "G711A" else 10
        while len(data) >= self.FRAME:
            body = b"\x00\x00\x01\xfa" + bytes([code, 2]) + struct.pack("<H", self.FRAME) + data[:self.FRAME]
            with self.s._lock:                                        # shared with the keepalive thread
                self.s.sock.sendall(struct.pack(HDR, 0xFF, 0, self.s.sid, self.s.seq, MSG_TALK_DATA, len(body)) + body); self.s.seq += 1
            data = data[self.FRAME:]
        self.rest = data


class ByTimePlayback(Playback):
    """Playback of one channel by time: `PlayMode` "ByTime" with a dummy file name (as the vendor client does) and the channel in HEADER BYTE 12 of the
    Claim and every control message. CONFIRMED on the test NVR: channels 1, 2, 6, 8 returned frames identical to ByName; with the channel only in
    the JSON the device always returns channel 0. The stream continues across file boundaries (one session, no chaining). The window may be
    long (the vendor client asks for the whole day); the first I-frame can be up to a GOP before `begin`."""
    DUMMY = "/idea0/2015-10-20/001/00.00.00-00.00.09[H][@bff][0].h264"   # placeholder name used by the vendor client (date 2015-10-20, tag [H])

    def __init__(self, session, channel, begin, end, stream_type=0):
        """stream_type: stream index, 0 = Main (default), 1 = Extra1 (sub), 2 = "Third". The NVR honours it only for ByTime: 0 and 2 gave
        identical main data, 1 and 3-6 an empty stream (no error) on the test NVR where sub is not recorded (docs/playback.md)."""
        self.s, self.channel, self.begin, self.end = session, channel, begin, end
        self.rec = RecFile(self.DUMMY, begin, end, 0)
        self.par = {"PlayMode": "ByTime", "FileName": self.DUMMY, "Channel": channel, "StreamType": stream_type, "Value": 0, "TransMode": "TCP"}

    def _act(self, msg, act, par=None):
        self.s.send(msg, {"Name": "OPPlayBack", "SessionID": self.s.sid_str, "OPPlayBack": {
            "Action": act, "Parameter": par or self.par, "StartTime": self.begin.strftime(FMT), "EndTime": self.end.strftime(FMT)}},
            channel=self.channel)

    def stop(self):
        self._act(MSG_PLAY_START, "Stop")

    def locate(self, when):
        if not self.begin <= when < self.end: raise ValueError("outside the window")
        self.begin = when
        self._act(MSG_PLAY_START, "Locate")


class Download(Playback):
    """Download of a recorded file window with the `DownloadStart` / `DownloadStop` actions (ByName). Same Claim and frame format as
    Playback; the device sends the window as fast as it can (very slow on the owner's older NVRs, per the project's notes). Data messages
    of any id other than keepalive replies are taken as data until the zero-length end message."""

    def start(self):
        self._act(MSG_PLAY_START, "DownloadStart")

    def stop(self):
        self._act(MSG_PLAY_START, "DownloadStop", {**self.par, "Channel": 0})

    def chunks(self):
        """Raw data (messages 1426, 32768 bytes each) until the zero-length end message. The first chunk starts in the MIDDLE of a frame
        (the window is cut by bytes, CONFIRMED), so use frames(), which drops bytes up to the first frame marker."""
        while True:
            _, body = self.s.recv()
            if not body: return
            yield body

    def frames(self, trim=None):
        return trim_frames(stream_frames(self.chunks(), resync=True), self.begin, trim)


def play_range(host, port, user, password, channel, begin, end, trim="gop", keepalive=None, prefetch=15):
    """Chain files covering [begin, end]: one new session per file (device never crosses a file boundary).
    Yields (type, bytes, ts). `trim` applies to the first file only (see trim_frames); later files start at their BeginTime.
    prefetch: when the current stream's I-frame time comes within this many seconds of the file end, log in and Claim the
    next file in a background thread, so only Start remains at the boundary (None/0 = open sequentially).
    A Claim waiting idle for the end of the current file worked at 15 s lead (one run); longer idle waits untested."""
    with Session(host, port, user, password) as s:
        files = sorted((f for f in s.list_files(channel, begin, end) if f.end > begin and f.begin < end), key=lambda f: f.begin)

    def open_pb(rec):
        s = Session(host, port, user, password, keepalive=keepalive)
        try:
            pb = Playback(s, rec, max(begin, rec.begin), min(end, rec.end)); pb.claim(); return pb
        except BaseException:
            s.close(); raise

    ready = {}                                               # index -> [thread, result list]
    def prepare(i):
        box = []
        def run():
            try: box.append(open_pb(files[i]))
            except BaseException as e: box.append(e)
        t = threading.Thread(target=run, daemon=True); t.start(); ready[i] = (t, box)

    try:
        for i, rec in enumerate(files):
            if i in ready:
                t, box = ready.pop(i); t.join(); pb = box[0]
                if isinstance(pb, BaseException): raise pb
            else:
                pb = open_pb(rec)
            try:
                pb.start()
                for t_, f, ts in pb.frames(trim if i == 0 else None):
                    if prefetch and ts and i + 1 < len(files) and i + 1 not in ready and \
                            (rec.end - dt.datetime(*ts)).total_seconds() <= prefetch:
                        prepare(i + 1)
                    yield t_, f, ts
            finally:
                pb.s.close()
    finally:                                                 # generator closed early: release prepared sessions
        for t, box in ready.values():
            t.join(timeout=15)
            if box and not isinstance(box[0], BaseException): box[0].s.close()
