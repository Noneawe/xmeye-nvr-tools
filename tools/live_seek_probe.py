"""Read-only seek test: one NEW session per seek (re-Claim on same session gives Ret 103). Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_seek_probe.py CHANNEL"""
import os, sys, struct, time, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d, fr
ch = int(sys.argv[1]); LENS = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else '5').split(',')]; F = "%Y-%m-%d %H:%M:%S"; env = os.environ

def session():
    c = d.Client(env["XMEYE_HOST"], int(env["XMEYE_PORT"]), timeout=10)
    c.login(env["XMEYE_USER"], env["XMEYE_PASSWORD"]); return c, f"0x{c.sid:08X}"

c, sid = session(); day = dt.date.today()
c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
       "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
f = c.recv_json()["OPFileQuery"][0]; c.close(); b = dt.datetime.strptime(f["BeginTime"], F)
par = {"PlayMode": "ByName", "FileName": f["FileName"], "StreamType": int(os.environ.get("PB_STREAMTYPE", 0)), "Value": 0, "TransMode": "TCP"}

def run(off, LEN, interrupt=False):
    c, sid = session()
    with c:
        t0 = (b + dt.timedelta(seconds=off)).strftime(F); t1 = (b + dt.timedelta(seconds=off + LEN)).strftime(F)
        def send(act, p=par):
            c.send(1424 if act == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid,
                   "OPPlayBack": {"Action": act, "Parameter": p, "StartTime": t0, "EndTime": t1}})
        send("Claim"); r = c.recv_json(); t = time.time()
        if r.get("Ret") != 100: print(off, "claim", r.get("Ret")); return
        send("Start"); data = bytearray(); c.sock.settimeout(15)
        while True:
            _, _, _, _, msg, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
            if n == 0: break
            data += c._exact(n)
            if interrupt and len(data) > 100000: send("Stop", {**par, "Channel": ch}); break
        hdr = next((x[1][4:8].hex() for x in fr.frames(bytes(data)) if x[0] in (0xFC, 0xFE)), None) if data else None
        print("  I-hdr[4:8]", hdr)
        ts = []
        try:
            for x in fr.frames(bytes(data)):
                if x[2]: ts.append(x[2])
        except ValueError as e: print("  parse:", e, data[:12].hex())  # interrupted stream ends mid-frame
        print(f"len={LEN} want {t0} first I-frame {ts[:1]} nI={len(ts)} bytes={len(data)} {time.time()-t:.1f}s interrupt={interrupt}")

for n in LENS:
    run(1800, n)
