#!/usr/bin/env python3
"""DVRIP PCAP/PCAPNG analyser. Needs tshark. Redacts credentials by default.

Usage: dvrip_pcap.py FILE [--port 34567] [--hist] [--dump MSGID[,..]] [--json]
Output never includes PassWord/SessionID values unless --no-redact.
"""
import argparse, collections, json, re, struct, subprocess, sys

HDR = "<BB2xII2xHI"          # head, version, sid, seq, msg, len  (20 bytes)
HDR_LEN = struct.calcsize(HDR)
SECRET = re.compile(r'("(?:PassWord|PasswordV2|Password|SessionID|SerialNo|SerialNumber|Token)"\s*:\s*)"[^"]*"', re.I)


NAMES = {1000: "Login", 1001: "LoginReply", 1006: "KeepAlive", 1020: "SystemInfo", 1040: "ConfigSet", 1042: "ConfigGet", 1048: "ChannelTitle", 1360: "SystemFunction",
         1362: "AbilityGet", 1410: "OPMonitor Start", 1412: "live data", 1413: "OPMonitor Claim", 1420: "OPPlayBack control", 1422: "playback data",
         1424: "OPPlayBack Claim", 1430: "OPTalk", 1432: "talk data", 1434: "OPTalk Claim", 1440: "OPFileQuery", 1444: "search by time (bitmap)", 1450: "OPTimeSetting",
         1452: "OPTimeQuery", 1470: "AuthorityList", 1472: "Users (contains password hashes)", 1474: "Groups", 1500: "alarm subscribe", 1504: "AlarmInfo push", 1560: "OPSNAP", 1610: "OPTUpData subscribe", 1612: "OPTUpData cancel",
         1616: "push Status.RecordState", 1618: "push Status.DigitChn", 1620: "push Status.TitleName", 1650: "password-recovery/language family",
         2038: "OPBreviaryPic (thumbnails)", 2260: "OPFileUpgradeIPCReq (device info)", 2270: "analytics ability masks", 2088: "DeviceInformation", 1562: "SET_IFRAME", 2140: "thumbnail data", 2280: "online users", 1446: "OPSCalendar", 1442: "OPLogQuery", 1640: "NET_RECORD_INFO (OPNetSerach)", 1460: "OPStorageManager", 2054: "push wifi/elect"}   # reply ids = request id + 1 (name shown for requests only); see COMMAND_CATALOG.md


def tcp_payloads(path, port):
    """Yield (stream, direction, epoch, bytes); direction 'C' = to device port."""
    cmd = ["tshark", "-r", path, "-Y", f"tcp.port=={port} && tcp.len>0", "-T", "fields",
           "-e", "tcp.stream", "-e", "frame.time_epoch", "-e", "tcp.dstport", "-e", "tcp.seq_raw", "-e", "tcp.payload"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    seen = set()
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) < 5 or not f[4]:
            continue
        key = (f[0], f[2], f[3])  # drop retransmissions
        if key in seen:
            continue
        seen.add(key)
        yield int(f[0]), ("C" if int(f[2]) == port else "S"), float(f[1]), bytes.fromhex(f[4].replace(":", ""))


def split_messages(path, port):
    """Reassemble per (stream, direction) and split into DVRIP messages."""
    bufs, times = collections.defaultdict(bytearray), {}
    for st, d, ts, data in tcp_payloads(path, port):
        b = bufs[(st, d)]
        if not b:
            times[(st, d)] = ts
        b += data
        while len(b) >= HDR_LEN:
            if b[0] != 0xFF:
                # raw A/V (OPMonitor) frames start 00 00 01 xx inside a message payload; resync
                del b[:1]
                continue
            head, ver, sid, seq, msg, n = struct.unpack_from(HDR, b)
            if len(b) < HDR_LEN + n:
                break
            yield dict(stream=st, dir=d, ts=ts, version=ver, sid=sid, seq=seq, msg=msg, len=n,
                       payload=bytes(b[HDR_LEN:HDR_LEN + n]))
            del b[:HDR_LEN + n]


def decode(p, redact=True):
    if not p or p[:3] == b"\x00\x00\x01":
        return None
    try:
        s = p.rstrip(b"\x00\x0a").decode("utf-8")
        json.loads(s)
    except Exception:
        return None
    return SECRET.sub(r'\1"<redacted>"', s) if redact else s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file"); ap.add_argument("--port", type=int, default=34567)
    ap.add_argument("--hist", action="store_true"); ap.add_argument("--dump", default="")
    ap.add_argument("--no-redact", action="store_true")
    a = ap.parse_args()
    want = {int(x) for x in a.dump.split(",") if x}
    hist = collections.Counter()
    for m in split_messages(a.file, a.port):
        hist[(m["dir"], m["msg"])] += 1
        if want and m["msg"] in want:
            print(f'{m["ts"]:.3f} s{m["stream"]} {m["dir"]} msg={m["msg"]} seq={m["seq"]} len={m["len"]}',
                  decode(m["payload"], not a.no_redact) or f'<binary {m["len"]}B {m["payload"][:8].hex()}>')
    if a.hist or not want:
        for (d, mid), n in sorted(hist.items(), key=lambda x: (x[0][1], x[0][0])):
            print(f"{d} {mid:5d} x{n}  {NAMES.get(mid, NAMES.get(mid - 1, '') if mid % 2 else '')}")


if __name__ == "__main__":
    main()
