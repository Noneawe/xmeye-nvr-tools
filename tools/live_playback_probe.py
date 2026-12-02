"""Read-only playback Start on a 5 s window. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD. Prints header/frame stats, no credentials.
Usage: live_playback_probe.py CHANNEL OUT.bin [MAX_SECONDS]"""
import os, sys, json, struct, time, datetime as dt, collections
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d
ch, out, limit = int(sys.argv[1]), sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 30
day = dt.date.today()
fmt = "%Y-%m-%d %H:%M:%S"
with d.Client(os.environ["XMEYE_HOST"], int(os.environ["XMEYE_PORT"]), timeout=10) as c:
    c.login(os.environ["XMEYE_USER"], os.environ["XMEYE_PASSWORD"])
    sid = f"0x{c.sid:08X}"
    c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {
        "BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59", "Channel": ch,
        "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
    f = c.recv_json()["OPFileQuery"][0]
    b = dt.datetime.strptime(f["BeginTime"], fmt)
    t0, t1 = b.strftime(fmt), (b + dt.timedelta(seconds=5)).strftime(fmt)
    par = {"PlayMode": "ByName", "FileName": f["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
    def pb(act, p=par):
        c.send(1420 if act != "Claim" else 1424, {"Name": "OPPlayBack", "SessionID": sid,
               "OPPlayBack": {"Action": act, "Parameter": p, "StartTime": t0, "EndTime": t1}})
    pb("Claim"); r = c.recv_json(); print("claim", {k: v for k, v in r.items() if k != "SessionID"})
    pb("Start")
    c.sock.settimeout(10)
    msgs, types, total, start = collections.Counter(), collections.Counter(), 0, time.time()
    first = []; buf = open(out, "wb")
    try:
        while time.time() - start < limit:
            h = c._exact(d.HDR_LEN)
            head, ver, s, seq, msg, n = struct.unpack(d.HDR, h)
            body = c._exact(n) if n else b""
            msgs[(msg, ver)] += 1; total += n; buf.write(body)
            if len(first) < 6: first.append((round(time.time() - start, 2), msg, n, body[:8].hex() if body[:1] != b"{" else body[:120].decode(errors="replace")))
            if body[:3] == b"\x00\x00\x01": types[hex(body[3])] += 1
            if n == 0: print("zero-length chunk -> end"); break
    except (TimeoutError, OSError) as e:
        print("stop reading:", type(e).__name__)
    finally:
        buf.close()
        try: pb("Stop", {**par, "Channel": ch}); c.sock.settimeout(3); print("stop reply", c.recv_json())
        except Exception as e: print("stop reply none:", type(e).__name__)
    print("window", t0, "->", t1, "elapsed", round(time.time() - start, 1), "bytes", total)
    print("msg/ver", dict(msgs)); print("frame types", dict(types))
    for x in first: print(x)
