"""Read-only experiment: OPPlayBack with PlayMode variants (no prior art found; hypothesis). Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_bytime_probe.py CHANNEL OFFSET_S LEN_S"""
import os, sys, struct, time, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d, fr
ch, off, LEN = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]); F = "%Y-%m-%d %H:%M:%S"; env = os.environ
day = dt.date.today(); b = dt.datetime.combine(day, dt.time())
t0 = (b + dt.timedelta(seconds=off)).strftime(F); t1 = (b + dt.timedelta(seconds=off + LEN)).strftime(F)
base = {"StreamType": 0, "Value": 0, "TransMode": "TCP"}
VARIANTS = {"param Channel (int)": ({"PlayMode": "ByTime", "Channel": ch, **base}, {}),
            "OPPlayBack.Channel": ({"PlayMode": "ByTime", **base}, {"Channel": ch}),
            "param+top Channel": ({"PlayMode": "ByTime", "Channel": ch, **base}, {"Channel": ch}),
            "param FileName=chan dir": ({"PlayMode": "ByTime", "FileName": f"/idea0/{day}/{ch+1:03d}", **base}, {})}
for name, (par, top) in VARIANTS.items():
    with d.Client(env["XMEYE_HOST"], int(env["XMEYE_PORT"]), timeout=10) as c:
        c.login(env["XMEYE_USER"], env["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
        def send(act):
            c.send(1424 if act == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid,
                   "OPPlayBack": {**top, "Action": act, "Parameter": par, "StartTime": t0, "EndTime": t1}})
        send("Claim"); r = c.recv_json(); print(name, "claim Ret", r.get("Ret"))
        if r.get("Ret") != 100: continue
        send("Start"); c.sock.settimeout(15); data = bytearray(); t = time.time()
        try:
            while True:
                _, _, _, _, msg, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
                if n == 0: break
                data += c._exact(n)
        except (TimeoutError, OSError) as e: print("  read ended:", type(e).__name__)
        ts = []
        try:
            for x in fr.frames(bytes(data)):
                if x[2]: ts.append(x[2])
        except ValueError: pass
        print(f"  want {t0} first I {ts[:1]} nI={len(ts)} bytes={len(data)} {time.time()-t:.1f}s")
