"""Read-only: concurrent ByName playback, one session per channel. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_multi_playback_probe.py N_CHANNELS LEN_S   (uses first N connected channels, window at +OFF s; optional 4th arg: comma channel list)"""
import os, sys, struct, time, threading, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d, fr, x
e, N, LEN = os.environ, int(sys.argv[1]), int(sys.argv[2]); OFF = int(sys.argv[3]) if len(sys.argv) > 3 else 1800; ONLY = [int(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else None; F = "%Y-%m-%d %H:%M:%S"; day = dt.date.today()
def sess():
    c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); return c, f"0x{c.sid:08X}"
c, sid = sess()
chans = [i for i, x in enumerate(c.named(1042, "NetWork.ChnStatus")["NetWork.ChnStatus"]) if x.get("Status") == "Connected" and (ONLY is None or i in ONLY)][:N]
files = {}
for ch in chans:
    c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
           "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
    fs = [f for f in c.recv_json().get("OPFileQuery", []) if "[R]" in f["FileName"] and f["BeginTime"].startswith(f"{day} 00:00:00")]
    if fs: files[ch] = fs[0]
c.close(); res = {}
def work(ch, go):
    b, en = (dt.datetime.strptime(files[ch][k], F) for k in ("BeginTime", "EndTime"))
    off = OFF if (en - b).total_seconds() >= OFF + LEN else 0  # file shorter than offset+window -> start at file begin
    t0 = (b + dt.timedelta(seconds=off)).strftime(F)
    t1 = (dt.datetime.strptime(t0, F) + dt.timedelta(seconds=LEN)).strftime(F)
    try:
        c, sid = sess(); par = {"PlayMode": "ByName", "FileName": files[ch]["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
        def send(a): c.send(1424 if a == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid, "OPPlayBack": {"Action": a, "Parameter": par, "StartTime": t0, "EndTime": t1}})
        go.wait(); t = time.time(); send("Claim"); r = c.recv_json()
        if r.get("Ret") != 100: res[ch] = f"claim Ret {r.get('Ret')}"; return
        send("Start"); c.sock.settimeout(20); data = bytearray()
        while True:
            _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
            if n == 0: break
            data += c._exact(n)
        ts = [x[2] for x in fr.frames(bytes(data)) if x[2]]
        res[ch] = f"file {en-b} want {t0[11:]} first I {ts[0][3:] if ts else None} nI={len(ts)} bytes={len(data)} {time.time()-t:.1f}s"
        c.close()
    except Exception as ex: res[ch] = f"ERR {type(ex).__name__} {ex}"
go = threading.Event(); th = [threading.Thread(target=work, args=(ch, go)) for ch in files]
for t in th: t.start()
time.sleep(1); T = time.time(); go.set()
for t in th: t.join()
print(f"{len(files)} concurrent sessions, wall {time.time()-T:.1f}s")
for ch in sorted(res): print(" ch", ch, res[ch])
