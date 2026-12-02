"""Library test against a fake DVRIP server on loopback (no NVR needed)."""
import importlib.util, json, pathlib, socket, struct, threading, time, unittest, datetime as dt
sp = importlib.util.spec_from_file_location("x", pathlib.Path(__file__).parent.parent / "xmeye_dvrip.py")
x = importlib.util.module_from_spec(sp); sp.loader.exec_module(x)

TS = (26 << 26) | (11 << 22) | (5 << 17) | (0 << 12) | (30 << 6)   # 2026-11-05 00:30:00
I = b"\0\0\1\xfc" + bytes(4) + struct.pack("<II", TS, 3) + b"abc"
P = b"\0\0\1\xfd" + struct.pack("<I", 2) + b"de"
STREAM = I + P + P


KA = []


EXT = [{"RecordMode": "ClosedRecord"}, {"RecordMode": "ConfigRecord"}]   # fake ExtRecord group (state of the fake device)

def pkt(msg, body, sid=7):
    return struct.pack(x.HDR, 0xFF, 1, sid, 0, msg, len(body)) + body


def server(files, listener, claims):
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=handle, args=(files, conn, claims), daemon=True).start()


EV = []


def handle(files, conn, claims):
    nclaim = 0
    while True:
        try:
            hdr = _exact(conn, x.HDR_LEN); _, _, _, _, msg, n = struct.unpack(x.HDR, hdr); b12 = hdr[12]
        except ConnectionError:
            return
        raw = _exact(conn, n)
        if msg == 1432:                                              # binary talk data, not JSON
            EV.append(("talk-data", raw)); continue
        req = json.loads(raw.rstrip(b"\0\n"))
        if msg == 1000:
            ok = req["PassWord"] == x.sofia_hash("pw")
            conn.sendall(pkt(1001, json.dumps({"Ret": 100 if ok else 106, "SessionID": "0x00000007"}).encode() + b"\n\0"))
        elif msg == 1040:
            n = req["Name"]; EV.append(("set", n, req[n]))
            if n == "ExtRecord": EXT[:] = req[n]
            conn.sendall(pkt(1041, json.dumps({"Ret": 607 if n == "Bad" else 100}).encode()))
        elif msg == 1444:
            ch = (req["OPFileQuery"]["LowChannel"]).bit_length() - 1
            raw = b"" if ch == 7 else struct.pack("<II", 1, ch) + bytes([0x31]) + b"\x00" * 719   # channel 7: nothing recorded -> empty body
            conn.sendall(pkt(1445, raw))
        elif msg == 1434:
            EV.append(("talk-claim", req["OPTalk"]["AudioFormat"]["EncodeType"])); conn.sendall(pkt(1435, json.dumps({"Ret": 100}).encode()))
        elif msg == 1430:
            EV.append(("talk-" + req["OPTalk"]["Action"].lower(),))
        elif msg == 1413:
            conn.sendall(pkt(1414, json.dumps({"Ret": 100, "Name": "OPMonitor"}).encode()))
        elif msg == 1410:
            if req["OPMonitor"]["Action"] == "Start":
                EV.append(("live", req["OPMonitor"]["Parameter"]["StreamType"], req["OPMonitor"]["Parameter"]["Channel"]))
                for k in range(0, len(STREAM), 5): conn.sendall(pkt(1412, STREAM[k:k + 5]))
            else: EV.append(("live-stop",))
        elif msg == 1560:
            if req["OPSNAP"]["Channel"] == 7:
                conn.sendall(pkt(1561, json.dumps({"Name": "OPSNAP", "Ret": 108}).encode()))
            else:
                jpg = b"\xff\xd8" + b"x" * 10 + b"\xff\xd9"
                for i, part in enumerate((jpg[:8], jpg[8:])):
                    conn.sendall(struct.pack("<BB2xIIBBHI", 0xFF, 1, 7, 0, 2, i, 1561, len(part)) + part)
        elif msg == 1500:
            conn.sendall(pkt(1501, json.dumps({"Name": "", "Ret": 100}).encode()))
            for st, t in (("Start", "2026-11-05 00:30:30"), ("Stop", "2026-11-05 00:31:10")):
                conn.sendall(pkt(1504, json.dumps({"AlarmInfo": {"Channel": 1, "Event": "VideoMotion", "StartTime": t, "Status": st}, "Name": "AlarmInfo"}).encode()))
            conn.sendall(pkt(1504, b"{ not json"))
        elif msg == 1610:
            conn.sendall(pkt(1611, json.dumps({"Name": "", "Ret": 100}).encode()))
            ut = req["OPTUpData"]["UpLoadDataType"]
            if ut == 2:
                for c, st in ((0, "Conneted"), (1, "NotConnected")):
                    conn.sendall(pkt(1618, json.dumps({"Name": "Status.DigitChn", "Ret": 100, "Status.DigitChn": {"Channel": c, "DigitState": st}}).encode()))
            elif ut == 8:
                conn.sendall(pkt(2054, json.dumps({"Remote": [{"Channel": 0, "Wifi": {"level": -1, "percent": -1}}]}).encode()))
        elif msg == 1612:
            EV.append(("status_stop", req["OPTUpData"]["UpLoadDataType"]))
            conn.sendall(pkt(1613, json.dumps({"Name": "", "Ret": 100}).encode()))
        elif msg == 2038 and req["OPBreviaryPic"]["Type"] == "J":          # fake device that returns pictures: 2 frames split over 2 messages + end
            def fr(tm, j): return b"\x00\x00\x01\xfe\x02\x40\x00\x00" + struct.pack("<II", tm, len(j)) + j
            t1 = (26 << 26) | (11 << 22) | (6 << 17) | (11 << 12) | (57 << 6) | 18
            data = fr(t1, b"\xff\xd8AAA\xff\xd9") + fr(t1 + 30, b"\xff\xd8BB\xff\xd9")
            conn.sendall(pkt(2039, data[:20])); conn.sendall(pkt(2039, data[20:])); conn.sendall(pkt(2039, b""))
        elif msg == 2038:
            conn.sendall(pkt(2039, json.dumps({"Name": "OPBreviaryPic", "Ret": 109 if req["OPBreviaryPic"]["Type"] == "*" else 100}).encode()))
        elif msg == 2088:
            conn.sendall(pkt(2089, json.dumps({"Name": "DeviceInformation", "Ret": 100, "DeviceInformation": {"ConnectNum": 1, "HardDisk": [{"IsCurrent": True, "RemainSpace": 5, "TotalSpace": 9}], "HardDiskNum": 1, "RecordState": [True, False], "Version": "v"}}).encode()))
        elif msg == 2280:
            conn.sendall(pkt(2281, json.dumps({"Name": "OPOnlineUsrList", "Ret": 100, "OPOnlineUsrList": {"usrList": [{"loginType": "DVRIP-Web", "usrAddress": "x", "usrName": "u"}]}}).encode()))
        elif msg == 1446:
            conn.sendall(pkt(1447, json.dumps({"Name": "OPSCalendar", "Ret": 100, "OPSCalendar": {"Mask": 0b10101}}).encode()))
        elif msg == 1442:
            pos = req["OPLogQuery"]["LogPosition"]
            page = [{"Data": "d", "Position": pos + i, "Time": "2026-11-05 00:00:00", "Type": "LogIn", "User": "s"} for i in range(128 if pos == 0 else 5)]
            conn.sendall(pkt(1443, json.dumps({"Name": "OPLogQuery", "Ret": 100, "OPLogQuery": page}).encode()))
        elif msg == 1450:
            EV.append(("settime", req["OPTimeSetting"])); conn.sendall(pkt(1451, json.dumps({"Ret": 100}).encode()))
        elif msg == 1452:
            conn.sendall(pkt(1453, json.dumps({"Ret": 100, "OPTimeQuery": "2026-11-05 12:00:01"}).encode()))
        elif msg == 1006:
            KA.append(req["Name"]); conn.sendall(pkt(1007, json.dumps({"Ret": 100}).encode()))
        elif msg == 1042:
            ret = 607 if req["Name"] == "Missing" else 100
            val = EXT if req["Name"] == "ExtRecord" else 1
            conn.sendall(pkt(1043, json.dumps({"Ret": ret, req["Name"]: val}).encode()))
        elif msg == 1440:
            conn.sendall(pkt(1441, json.dumps({"Ret": 100, "OPFileQuery": files}).encode()))
        elif msg == 1424:
            EV.append(("hdr12", 1424, b12))
            claims.append(req["OPPlayBack"]["StartTime"]); nclaim += 1
            EV.append(("claim", req["OPPlayBack"]["Parameter"]["FileName"]))
            ret = 103 if nclaim > 1 else 100
            conn.sendall(pkt(1425, json.dumps({"Ret": ret}).encode()))
        elif msg == 1420 and req["OPPlayBack"]["Action"] in ("Fast", "Slow"):
            EV.append((req["OPPlayBack"]["Action"], req["OPPlayBack"]["Parameter"]["Value"]))
        elif msg == 1420 and req["OPPlayBack"]["Action"] in ("Start", "Stop") and "2015-10-20" in req["OPPlayBack"]["Parameter"]["FileName"]:
            EV.append(("hdr12", 1420, b12, req["OPPlayBack"]["Action"]))
            if req["OPPlayBack"]["Action"] == "Start":
                for k in range(0, len(STREAM), 9): conn.sendall(pkt(1422, STREAM[k:k + 9]))
                conn.sendall(pkt(1422, b""))
        elif msg == 1420 and req["OPPlayBack"]["Action"] == "DownloadStart":
            EV.append(("download",))
            data = b"\x12\x34\x56mid-frame-garbage" + STREAM + b"\xff" * 9 + STREAM      # starts mid-frame, 0xFF padding between segments
            for k in range(0, len(data), 11): conn.sendall(pkt(1426, data[k:k + 11]))
            conn.sendall(pkt(1426, b""))
        elif msg == 1420 and req["OPPlayBack"]["Action"] == "Locate":
            EV.append(("locate", req["OPPlayBack"]["StartTime"]))
        elif msg == 1420 and req["OPPlayBack"]["Action"] == "Start":
            EV.append(("start", req["OPPlayBack"]["Parameter"]["FileName"]))
            for k in range(0, len(STREAM), 7):                      # odd chunking: not frame aligned
                conn.sendall(pkt(1422, STREAM[k:k + 7]))
            time.sleep(0.3)
            EV.append(("end", req["OPPlayBack"]["Parameter"]["FileName"]))
            conn.sendall(pkt(1422, b""))


def _exact(c, n):
    out = b""
    while len(out) < n:
        d = c.recv(n - len(out))
        if not d: raise ConnectionError
        out += d
    return out


def names_b(seq, b, m):
    return [f for _, f, _ in x.trim_frames(iter(seq), b, m)]


class T(unittest.TestCase):
    def setUp(self):
        self.l = socket.socket(); self.l.bind(("127.0.0.1", 0)); self.l.listen(5)
        self.files = [{"FileName": "/idea0/f1", "BeginTime": "2026-11-05 00:00:00", "EndTime": "2026-11-05 01:00:00",
                       "FileLength": "0x10", "DiskNo": 0, "SerialNo": 0}]
        self.claims = []
        threading.Thread(target=server, args=(self.files, self.l, self.claims), daemon=True).start()
        EV.clear()
        self.port = self.l.getsockname()[1]

    def test_flow(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            self.assertEqual(s.config("General"), 1)
            with self.assertRaises(x.DvripError) as e: s.config("Missing")
            self.assertEqual(e.exception.ret, 607)
            b = dt.datetime(2026, 11, 5, 0, 30)
            files = s.list_files(0, b, b + dt.timedelta(minutes=1))
            self.assertEqual(files[0].name, "/idea0/f1")
            pb = x.Playback(s, files[0], b, b + dt.timedelta(seconds=3))   # window below minimum -> extended
            self.assertEqual((pb.end - pb.begin).seconds, x.MIN_WINDOW_S)
            pb.claim(); pb.start()
            out = list(pb.frames())
            self.assertEqual([t for t, _, _ in out], [0xFC, 0xFD, 0xFD])
            self.assertEqual(out[0][2], (2026, 11, 5, 0, 30, 0))
            with self.assertRaises(x.DvripError) as e: pb.claim()          # second Claim on a session
            self.assertEqual(e.exception.ret, 103)

    def test_keepalive(self):
        KA.clear()
        with x.Session("127.0.0.1", self.port, "u", "pw", keepalive=0.05) as s:
            time.sleep(0.35)
            self.assertEqual(s.config("General"), 1)        # 1007 replies queued before this must be swallowed
            self.assertIsNone(s.keepalive_error)
        self.assertGreaterEqual(len(KA), 3); self.assertEqual(set(KA), {"KeepAlive"})
        n = len(KA); time.sleep(0.2); self.assertEqual(len(KA), n)   # thread stops after close

    def test_play_range_prefetch(self):
        self.files[:] = [
            {"FileName": "f1", "BeginTime": "2026-11-05 00:29:00", "EndTime": "2026-11-05 00:30:05", "FileLength": "0x1", "DiskNo": 0, "SerialNo": 0},
            {"FileName": "f2", "BeginTime": "2026-11-05 00:30:05", "EndTime": "2026-11-05 00:31:00", "FileLength": "0x1", "DiskNo": 0, "SerialNo": 0}]
        a = dt.datetime(2026, 11, 5, 0, 29, 30); b = dt.datetime(2026, 11, 5, 0, 30, 30)
        out = list(x.play_range("127.0.0.1", self.port, "u", "pw", 0, a, b, trim=None, prefetch=15))
        self.assertEqual(len(out), 6)                                      # 3 frames per file
        ev = [e for e in EV]
        self.assertLess(ev.index(("claim", "f2")), ev.index(("end", "f1")))   # next Claim happened before the current stream ended
        self.assertLess(ev.index(("end", "f1")), ev.index(("start", "f2")))   # Start only after it ended
        EV.clear()
        list(x.play_range("127.0.0.1", self.port, "u", "pw", 0, a, b, trim=None, prefetch=None))
        self.assertGreater(EV.index(("claim", "f2")), EV.index(("end", "f1")))  # sequential when off

    def test_locate(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            b = dt.datetime(2026, 11, 5, 0, 29, 30)
            rec = x.RecFile("f1", dt.datetime(2026, 11, 5, 0, 29), dt.datetime(2026, 11, 5, 0, 31), 1)
            pb = x.Playback(s, rec, b, b + dt.timedelta(seconds=30)); pb.claim(); pb.start()
            pb.locate(dt.datetime(2026, 11, 5, 0, 30, 30))
            with self.assertRaises(ValueError): pb.locate(dt.datetime(2026, 11, 5, 1))
            list(pb.frames())                                          # drain, server sends the stream after Start
            time.sleep(0.1)
        self.assertIn(("locate", "2026-11-05 00:30:30"), EV)

    def test_speed(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            b = dt.datetime(2026, 11, 5, 0, 29, 30)
            rec = x.RecFile("f1", dt.datetime(2026, 11, 5, 0, 29), dt.datetime(2026, 11, 5, 0, 31), 1)
            pb = x.Playback(s, rec, b, b + dt.timedelta(seconds=30)); pb.claim()
            pb.speed(3); pb.speed(-2); pb.speed(0)
            with self.assertRaises(ValueError): pb.speed(5)
            pb.start(); list(pb.frames()); time.sleep(0.1)
        self.assertEqual([e for e in EV if e[0] in ("Fast", "Slow")], [("Fast", 3), ("Slow", 2), ("Slow", 0)])

    def test_set_config(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            s.set_config("Camera.Param.[9]", {"DayNightColor": "0x00000001"})
            with self.assertRaises(x.DvripError) as e: s.set_config("Bad", {})
            self.assertEqual(e.exception.ret, 607)
        self.assertIn(("set", "Camera.Param.[9]", {"DayNightColor": "0x00000001"}), EV)

    def test_timeline(self):
        mk = lambda n, a, z: x.RecFile(n, dt.datetime(2026, 11, 5, *a), dt.datetime(2026, 11, 5, *z), 1)
        fs = [mk("/x/a[R][@1][0].h264", (0, 0), (1, 0)), mk("/x/b[M][@2][0].h264", (0, 30, 20), (0, 31, 40)), mk("/x/c.h264", (2, 0), (2, 1))]
        self.assertEqual(fs[0].kind, "R"); self.assertEqual(fs[1].kind, "M"); self.assertIsNone(fs[2].kind)
        m = x.minute_map(fs, dt.date(2026, 11, 5))
        self.assertEqual(len(m), 1440)
        self.assertEqual((m[0], m[59], m[60]), (1, 1, 0))          # R covers 00:00-00:59
        self.assertEqual((m[29], m[30], m[31], m[32]), (1, 3, 3, 1))  # M overlaps minutes 30 and 31 (00:30:20-00:31:40)
        self.assertEqual(m[120], 0)                                   # untagged file adds no event bit

    def test_device_minute_map(self):
        # rule read from the NVR firmware (section 39): minutes [begin, end), end minute not marked, 2 s files ignored, R = 1, M = 3
        d = dt.datetime(2026, 11, 5); at = lambda h, m, sec=0: d + dt.timedelta(hours=h, minutes=m, seconds=sec)
        mk = lambda k, b, e: x.RecFile("/x/f[%s][@1][0].h264" % k, b, e, 1)
        fs = [mk("M", at(0, 6, 34), at(0, 7, 3)), mk("R", at(0, 7, 3), at(0, 9)), mk("M", at(0, 20, 10), at(0, 20, 40)),
              mk("R", at(0, 30), at(0, 30, 2)), mk("R", at(23, 58), d + dt.timedelta(days=1))]
        m = x.device_minute_map(fs, d.date())
        self.assertEqual(m[5:10], [0, 3, 1, 1, 0])          # M marks minute 6 only; its end minute 7 gets the R file; minute 9 is the end minute of R
        self.assertEqual((m[20], m[30]), (3, 0))            # file inside one minute is marked, a 2 s file is ignored
        self.assertEqual(m[1437:], [0, 1, 1])               # a file ending at midnight marks up to minute 1439

    def test_device_minute_map_limits(self):
        # same rule (section 39): files of 7201 s or more are ignored, 7200 s is still marked; overlapping files OR their values (R 1 | M 3 = 3)
        d = dt.datetime(2026, 11, 5); at = lambda h, m: d + dt.timedelta(hours=h, minutes=m)
        mk = lambda k, b, e: x.RecFile("/x/f[%s][@1][0].h264" % k, b, e, 1)
        m = x.device_minute_map([mk("R", at(1, 0), at(3, 0)), mk("R", at(5, 0), at(7, 0) + dt.timedelta(seconds=1)),
                                 mk("R", at(10, 0), at(10, 5)), mk("M", at(10, 2), at(10, 4))], d.date())
        self.assertEqual((m[60], m[179], m[180]), (1, 1, 0))             # exactly 7200 s: marked up to, not including, the end minute
        self.assertEqual(sum(m[300:421]), 0)                             # 7201 s: ignored entirely
        self.assertEqual(m[600:606], [1, 1, 3, 3, 1, 0])                 # overlap ORs the values

    def test_status_push(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            self.assertEqual(s.status("online"), {0: {"Channel": 0, "DigitState": "Conneted"}, 1: {"Channel": 1, "DigitState": "NotConnected"}})
            self.assertEqual(s.status("wifi"), [{"Channel": 0, "Wifi": {"level": -1, "percent": -1}}])
            s.subscribe_status("record")                       # ack only, no pushes in the fake
            self.assertIsNone(s.next_status(0.2))
            s.unsubscribe_status("record")
        self.assertEqual([e for e in EV if e[0] == "status_stop"], [("status_stop", 2), ("status_stop", 8), ("status_stop", 1)])

    def test_thumbnails_request(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            a = dt.datetime(2026, 11, 5, 0, 0, 0)
            self.assertEqual(s.thumbnails(0, a, a + dt.timedelta(minutes=10)), 109)
            self.assertEqual(s.thumbnails(0, a, a + dt.timedelta(minutes=10), kind="M"), 100)

    def test_thumbnail_pictures(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            a = dt.datetime(2026, 11, 6, 11, 0, 0)
            pics = s.thumbnail_pictures(0, a, a + dt.timedelta(hours=1), kind="J")
            self.assertEqual([p[0] for p in pics], [dt.datetime(2026, 11, 6, 11, 57, 18), dt.datetime(2026, 11, 6, 11, 57, 48)])
            self.assertEqual([p[1] for p in pics], [b"\xff\xd8AAA\xff\xd9", b"\xff\xd8BB\xff\xd9"])
            self.assertEqual(s.thumbnails(0, a, a + dt.timedelta(hours=1), kind="J"), 100)      # old API drains pictures instead of crashing
            with self.assertRaises(x.DvripError): s.thumbnail_pictures(0, a, a + dt.timedelta(hours=1))   # Ret 109 in the fake

    def test_device_queries(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            self.assertEqual(s.device_information()["RecordState"], [True, False])
            self.assertEqual(s.online_users()[0]["usrName"], "u")
            self.assertEqual(s.calendar(0, 2026, 11), [1, 3, 5])
            self.assertEqual(len(s.logs(dt.datetime(2026, 11, 5), dt.datetime(2026, 11, 6))), 133)   # 128 + 5: paging by Position

    def test_ext_record(self):
        EXT[:] = [{"RecordMode": "ClosedRecord"}, {"RecordMode": "ConfigRecord"}]
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            self.assertEqual([c["RecordMode"] for c in s.ext_record()], ["ClosedRecord", "ConfigRecord"])
            self.assertEqual(s.ext_record(1)["RecordMode"], "ConfigRecord")

    def test_set_ext_record_mode(self):
        EXT[:] = [{"RecordMode": "ClosedRecord", "Mask": 1}, {"RecordMode": "ConfigRecord", "Mask": 2}]
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            plan = s.set_ext_record_mode(0, "ConfigRecord")                      # dry run: nothing sent
            self.assertEqual(plan[0]["RecordMode"], "ConfigRecord"); self.assertEqual(EXT[0]["RecordMode"], "ClosedRecord")
            self.assertFalse([e for e in EV if e[:2] == ("set", "ExtRecord")])
            for bad in ((2, "ConfigRecord"), (0, "ManualRecord"), (-1, "ClosedRecord")):
                with self.assertRaises(ValueError): s.set_ext_record_mode(*bad)
            s.set_ext_record_mode(0, "ConfigRecord", apply=True)                 # whole list written, only RecordMode changed
            self.assertEqual(EXT, [{"RecordMode": "ConfigRecord", "Mask": 1}, {"RecordMode": "ConfigRecord", "Mask": 2}])

    def test_alarms_and_timeline_link(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            self.assertEqual(s.device_time(), dt.datetime(2026, 11, 5, 12, 0, 1))
            s.subscribe_alarms()
            a, b, c = s.next_alarm(2), s.next_alarm(2), s.next_alarm(0.3)    # c: garbage frame is skipped, then timeout
            self.assertEqual((a.channel, a.event, a.status), (1, "VideoMotion", "Start"))
            self.assertEqual(b.status, "Stop"); self.assertIsNone(c)
        mk = lambda n, a, z: x.RecFile(n, dt.datetime(2026, 11, 5, *a), dt.datetime(2026, 11, 5, *z), 1)
        files = {1: [mk("/r[R][@1][0].h264", (0, 0), (1, 0)), mk("/m[M][@2][0].h264", (0, 30, 20), (0, 31, 40))], 0: []}
        linked = x.link_alarms([a, b], files)
        self.assertEqual(len(linked), 1); self.assertEqual(linked[0][1].kind, "M")           # prefers the [M] file
        late = {1: [mk("/r[R][@1][0].h264", (0, 0), (0, 30, 40)), mk("/m[M][@2][0].h264", (0, 30, 31), (0, 31, 40))]}   # M starts 1 s after the alarm
        self.assertEqual(x.link_alarms([a], late)[0][1].kind, "M")
        self.assertEqual(x.link_alarms([a], late, slack=0)[0][1].kind, "R")
        self.assertIsNone(x.link_alarms([x.AlarmEvent(0, "VideoMotion", "Start", a.time)], files)[0][1])  # other channel: no file
        m = x.minute_map(files[1], dt.date(2026, 11, 5)); x.overlay_alarms(m, [a, b], dt.date(2026, 11, 5))
        self.assertEqual((m[29] & x.PUSH_BIT, m[30] & x.PUSH_BIT, m[31] & x.PUSH_BIT, m[32] & x.PUSH_BIT), (0, x.PUSH_BIT, x.PUSH_BIT, 0))
        lone = x.overlay_alarms([0] * 1440, [x.AlarmEvent(2, "X", "Start", a.time)], dt.date(2026, 11, 5))   # unmatched Start -> own minute
        self.assertEqual(lone[30], x.PUSH_BIT)

    def test_day_timeline_and_set_time(self):
        self.files[:] = [{"FileName": "/i/001/00.00.00-01.00.00[R][@1][0].h264", "BeginTime": "2026-11-05 00:00:00", "EndTime": "2026-11-05 01:00:00", "FileLength": "0x1", "DiskNo": 0, "SerialNo": 0},
                         {"FileName": "/i/001/00.30.31-00.31.40[M][@2][0].h264", "BeginTime": "2026-11-05 00:30:31", "EndTime": "2026-11-05 00:31:40", "FileLength": "0x1", "DiskNo": 0, "SerialNo": 0},
                         {"FileName": "/i/001/23.00.00-00.10.00[R][@3][0].h264", "BeginTime": "2026-11-04 23:00:00", "EndTime": "2026-11-05 00:10:00", "FileLength": "0x1", "DiskNo": 0, "SerialNo": 0}]
        ev = lambda c, st, t: x.AlarmEvent(c, "VideoMotion", st, dt.datetime.fromisoformat(t))
        al = [ev(1, "Start", "2026-11-05 00:30:30"), ev(1, "Stop", "2026-11-05 00:31:10"), ev(2, "Start", "2026-11-05 00:30:30"), ev(1, "Start", "2026-11-06 00:30:30")]
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            tl = x.day_timeline(s, 1, dt.date(2026, 11, 5), al)          # the fake server returns these files for any channel
            s.set_device_time(dt.datetime(2026, 11, 5, 12, 0, 5))
        self.assertEqual(tl.files[0].begin, dt.datetime(2026, 11, 4, 23))   # sorted; the midnight-crossing file is kept
        self.assertEqual([(a.channel, a.status) for a in tl.alarms], [(1, "Start"), (1, "Stop")])   # other channel and next day dropped
        self.assertEqual(len(tl.links), 1); self.assertEqual(tl.links[0][1].kind, "M")
        self.assertEqual([(f.kind, len(evs)) for f, evs in tl.motion], [("M", 1)])
        self.assertEqual((tl.minutes[5] & 1, tl.minutes[59] & 1, tl.minutes[60]), (1, 1, 0))   # R covers 00:00-00:59 only
        self.assertTrue(tl.minutes[30] & 2 and tl.minutes[30] & x.PUSH_BIT)   # motion file + push alarm in minute 30
        self.assertEqual(tl.recorded_minutes, 60)
        self.assertIn(("settime", "2026-11-05 12:00:05"), EV)

    def test_live_snapshot_download(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            with x.Live(s, 3, "sub") as lv:
                got = []
                for fr in lv.frames():
                    got.append(fr)
                    if len(got) == 3: break
            self.assertEqual([t for t, _, _ in got], [0xFC, 0xFD, 0xFD]); self.assertEqual(got[0][2], (2026, 11, 5, 0, 30, 0))
            self.assertEqual(s.snapshot(1, method="opsnap"), b"\xff\xd8" + b"x" * 10 + b"\xff\xd9")     # two chunks reassembled
            with self.assertRaises(x.DvripError) as e: s.snapshot(7, method="opsnap")                 # JSON error reply (108)
            self.assertEqual(e.exception.ret, 108)
            real = x.jpeg_from_iframe; x.jpeg_from_iframe = lambda f: b"JPG" + f[:1]
            try: self.assertEqual(s.snapshot(2), b"JPG\x00")                                             # default method: live I-frame
            finally: x.jpeg_from_iframe = real
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:        # fresh session: the Live one still has unread stream data queued
            rec = x.RecFile("f", dt.datetime(2026, 11, 5), dt.datetime(2026, 11, 5, 1), 1)
            d = x.Download(s, rec, dt.datetime(2026, 11, 5, 0, 30), dt.datetime(2026, 11, 5, 0, 31)); d.claim(); d.start()
            fr = list(d.frames())
        self.assertEqual([t for t, _, _ in fr], [0xFC, 0xFD, 0xFD] * 2)       # garbage prefix and 0xFF padding skipped, both segments kept
        self.assertEqual(b"".join(x.to_annexb(fr)), (b"abc" + b"de" + b"de") * 2)  # video bodies without headers
        self.assertEqual(b"".join(x.to_annexb(fr[1:3])), b"")                     # no I-frame first: dropped
        self.assertIn(("live", "Extra1", 3), EV); self.assertIn(("live-stop",), EV); self.assertIn(("download",), EV)

    def test_audio(self):
        self.assertEqual((x._alaw(0xD5), x._alaw(0x55), x._alaw(0x2A), x._alaw(0xAA)), (8, -8, -32256, 32256))   # A-law reference points
        self.assertEqual((x._ulaw(0xFF), x._ulaw(0x7F), x._ulaw(0x00), x._ulaw(0x80)), (0, 0, -32124, 32124))   # mu-law reference points
        mk = lambda code, rate, data: b"\x00\x00\x01\xfa" + bytes([code, rate]) + struct.pack("<H", len(data)) + data
        a1, a2 = mk(14, 2, b"\xd5\x55"), mk(14, 2, b"\xaa")
        fr = [(0xFA, a1, None), (0xFD, b"v", None), (0xFA, a2, None)]
        self.assertEqual(x.audio_format(a1), ("G711A", 8000))
        rate, pcm = x.audio_pcm(fr); self.assertEqual(rate, 8000); self.assertEqual(struct.unpack("<3h", pcm), (8, -8, 32256))
        self.assertEqual(x.audio_pcm([(0xFD, b"v", None)]), (None, b""))
        with self.assertRaises(ValueError): x.audio_pcm([(0xFA, mk(1, 2, b"x"), None)])               # unknown codec
        with self.assertRaises(ValueError): x.audio_pcm([(0xFA, a1, None), (0xFA, mk(14, 4, b"x"), None)])   # rate change
        import tempfile, wave, os
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.wav"); self.assertAlmostEqual(x.write_wav(p, fr), 3 / 8000)
            with wave.open(p) as w: self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()), (1, 2, 8000, 3))
            self.assertEqual(x.write_wav(os.path.join(d, "none.wav"), [(0xFD, b"v", None)]), 0.0)
            self.assertFalse(os.path.exists(os.path.join(d, "none.wav")))

    def test_talk_frames(self):
        EV.clear()
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            with x.Talk(s) as t:
                t.send(b"\x55" * 700); t.send(b"\x55" * 20)           # 2 full frames + 60 left, then 80 left; no new frame yet
                t.send(b"\x55" * 240)                                  # 320 -> third frame
            time.sleep(0.2)
        data = [e[1] for e in EV if e[0] == "talk-data"]
        self.assertEqual(len(data), 3); self.assertTrue(all(len(d) == 328 and d[:6] == b"\x00\x00\x01\xfa\x0e\x02" and d[6:8] == b"\x40\x01" for d in data))
        self.assertIn(("talk-claim", "G711_ALAW"), EV); self.assertIn(("talk-start",), EV); self.assertIn(("talk-stop",), EV)

    def test_record_bitmap(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            bm = s.record_bitmap(5, dt.date(2026, 11, 5))
        self.assertEqual(len(bm), 1440); self.assertEqual(bm[:3], [1, 3, 0]); self.assertEqual(sum(bm), 4)   # low nibble first

    def test_record_bitmap_no_recording(self):
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            with self.assertRaises(x.DvripError) as e: s.record_bitmap(7, dt.date(2026, 11, 5))
        self.assertEqual(e.exception.ret, 119)

    def test_bytime_channel_in_header(self):
        EV.clear()
        with x.Session("127.0.0.1", self.port, "u", "pw") as s:
            pb = x.ByTimePlayback(s, 5, dt.datetime(2026, 11, 5), dt.datetime(2026, 11, 5, 23, 59, 59))
            pb.claim(); pb.start(); fr = list(pb.frames()); pb.stop(); time.sleep(0.2)
        self.assertEqual([t for t, _, _ in fr], [0xFC, 0xFD, 0xFD])
        self.assertIn(("hdr12", 1424, 5), EV); self.assertIn(("hdr12", 1420, 5, "Start"), EV); self.assertIn(("hdr12", 1420, 5, "Stop"), EV)
        with self.assertRaises(ValueError): pb.locate(dt.datetime(2026, 11, 7))

    def test_bad_login(self):
        with self.assertRaises(x.DvripError) as e: x.Session("127.0.0.1", self.port, "u", "wrong")
        self.assertEqual(e.exception.ret, 106)

    def test_window_clamped_to_file(self):
        rec = x.RecFile("n", dt.datetime(2026, 11, 5), dt.datetime(2026, 11, 5, 0, 0, 4), 1)
        with self.assertRaises(ValueError): x.Playback(None, rec, dt.datetime(2026, 11, 5, 0, 1), dt.datetime(2026, 11, 5, 0, 2))
        pb = x.Playback(None, rec, dt.datetime(2026, 11, 4, 23), dt.datetime(2026, 11, 5, 0, 0, 1))
        self.assertEqual((pb.begin, pb.end), (rec.begin, rec.end))

    def test_trim(self):
        def i(sec): return (2026, 11, 5, 0, 0, sec)
        seq = [(0xFA, b"a0", None), (0xFC, b"I0", i(0)), (0xFD, b"p0", None), (0xFC, b"I8", i(8)), (0xFD, b"p8", None),
               (0xFC, b"I16", i(16)), (0xFD, b"p16", None)]
        b = dt.datetime(2026, 11, 5, 0, 0, 10)
        names = lambda m: [f for _, f, _ in x.trim_frames(iter(seq), b, m)]
        self.assertEqual(names(None), [f for _, f, _ in seq])
        self.assertEqual(names("gop"), [b"I16", b"p16"])                      # first I >= 00:00:10
        self.assertEqual(names("preroll"), [b"I8", b"p8", b"I16", b"p16"])    # GOP containing 00:00:10
        self.assertEqual(names("gop")[:1], [b"I16"])
        b2 = dt.datetime(2026, 11, 5, 0, 0, 20)                              # begin past the last I-frame
        self.assertEqual(names_b(seq, b2, "gop"), [])
        self.assertEqual(names_b(seq, b2, "preroll"), [b"I16", b"p16"])      # stream ended inside begin GOP
        self.assertEqual(names_b(seq, dt.datetime(2026, 11, 5), "gop"), [f for _, f, _ in seq[1:]])  # exact I at begin kept, leading audio dropped
        with self.assertRaises(ValueError): list(x.trim_frames(iter(seq), b, "x"))

    def test_garbage_raises(self):
        with self.assertRaises(ValueError): list(x.frames(b"\1\2\3\4\5\6\7\8\9"))


if __name__ == "__main__":
    unittest.main()
