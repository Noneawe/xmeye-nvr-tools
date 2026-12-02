"""Read-only: compare a playback window played straight vs with Pause(4 s)/Continue in the middle. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_pause_continuity_probe.py CHANNEL"""
import os, sys, struct, time, hashlib, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d, fr
e, ch = os.environ, int(sys.argv[1]); F = "%Y-%m-%d %H:%M:%S"; day = dt.date.today()
def sess():
    c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); return c, f"0x{c.sid:08X}"
c, sid = sess()
c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
       "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
a = c.recv_json()["OPFileQuery"][0]; c.close(); b = dt.datetime.strptime(a["BeginTime"], F)
t0, t1 = (b + dt.timedelta(seconds=600)).strftime(F), (b + dt.timedelta(seconds=630)).strftime(F)
par = {"PlayMode": "ByName", "FileName": a["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
def play(pause):
    c, sid = sess()
    def send(x): c.send(1424 if x == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid, "OPPlayBack": {"Action": x, "Parameter": par, "StartTime": t0, "EndTime": t1}})
    send("Claim"); assert c.recv_json().get("Ret") == 100; send("Start"); data = bytearray(); paused = False
    c.sock.settimeout(20)
    while True:
        _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
        if n == 0: break
        data += c._exact(n)
        if pause and not paused and len(data) > 400000:
            paused = True; send("Pause"); end = time.time() + 4; c.sock.settimeout(0.5)
            while time.time() < end:  # drain in-flight data
                try:
                    _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN)); data += c._exact(n) if n else b""
                except (TimeoutError, OSError): pass
            send("Continue"); c.sock.settimeout(20)
    c.close(); return bytes(data)
A, B = play(False), play(True)
fa = [hashlib.sha1(x[1]).hexdigest() for x in fr.frames(A)]; fb = [hashlib.sha1(x[1]).hexdigest() for x in fr.frames(B)]
print("straight bytes", len(A), "frames", len(fa), "| paused bytes", len(B), "frames", len(fb), "| streams identical", A == B)
print("frame sequences equal", fa == fb, "| dup frames in paused", len(fb) - len(set(fb)), "dup in straight", len(fa) - len(set(fa)))
if fa != fb:
    i = next((k for k, (x, y) in enumerate(zip(fa, fb)) if x != y), min(len(fa), len(fb)))
    print("first difference at frame index", i, "of", len(fa), "| missing from paused", len(set(fa) - set(fb)), "extra in paused", len(set(fb) - set(fa)))
