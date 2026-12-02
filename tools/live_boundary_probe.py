"""Read-only: ByName playback whose window crosses into the NEXT file. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_boundary_probe.py CHANNEL BEFORE_S AFTER_S  (window = first file end -BEFORE .. +AFTER)"""
import os, sys, struct, time, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d, fr
e, ch, B, A = os.environ, int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]); F = "%Y-%m-%d %H:%M:%S"; day = dt.date.today()
c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
       "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
fs = c.recv_json()["OPFileQuery"]; c.close()
a, nxt = fs[0], fs[1]; end = dt.datetime.strptime(a["EndTime"], F)
NEXT = len(sys.argv) > 4  # 4th arg: play the NEXT file from its BeginTime instead
if NEXT: a, end = nxt, dt.datetime.strptime(nxt['BeginTime'], F); B = 0
print("A", a["BeginTime"][11:], a["EndTime"][11:], "| next", nxt["BeginTime"][11:], nxt["EndTime"][11:])
t0, t1 = (end - dt.timedelta(seconds=B)).strftime(F), (end + dt.timedelta(seconds=A)).strftime(F)
c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
par = {"PlayMode": "ByName", "FileName": a["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
def send(x): c.send(1424 if x == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid, "OPPlayBack": {"Action": x, "Parameter": par, "StartTime": t0, "EndTime": t1}})
send("Claim"); r = c.recv_json(); print("window", t0[11:], "->", t1[11:], "claim", r.get("Ret"))
send("Start"); c.sock.settimeout(20); data = bytearray(); t = time.time()
try:
    while True:
        _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
        if n == 0: print("zero-length end"); break
        data += c._exact(n)
except Exception as ex: print("read ended", type(ex).__name__)
ts = []
try:
    for x in fr.frames(bytes(data)):
        if x[2]: ts.append("%02d:%02d:%02d" % x[2][3:])
except ValueError as ex: print("parse", ex)
print(f"bytes={len(data)} {time.time()-t:.1f}s I-frames={ts}")
c.close()
