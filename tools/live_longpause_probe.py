"""Read-only: long Pause then Continue; optional KeepAlive(1006) during pause. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD.
Usage: live_longpause_probe.py CHANNEL PAUSE_S KEEPALIVE_EVERY_S(0=none)"""
import os, sys, struct, time, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d
e, ch, P, KA = os.environ, int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]); F = "%Y-%m-%d %H:%M:%S"; day = dt.date.today()
c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
       "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
a = c.recv_json()["OPFileQuery"][0]; b = dt.datetime.strptime(a["BeginTime"], F)
t0, t1 = (b + dt.timedelta(seconds=600)).strftime(F), (b + dt.timedelta(seconds=1500)).strftime(F)  # 15 min window: still running after pause
par = {"PlayMode": "ByName", "FileName": a["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
def send(x): c.send(1424 if x == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid, "OPPlayBack": {"Action": x, "Parameter": par, "StartTime": t0, "EndTime": t1}})
send("Claim"); assert c.recv_json().get("Ret") == 100; send("Start")
def drain(secs, tag):
    end = time.time() + secs; got = 0; other = []; c.sock.settimeout(0.5); nxt = time.time() + KA if KA else None
    try:
        while time.time() < end:
            if nxt and time.time() >= nxt:
                c.send(1006, {"Name": "KeepAlive", "SessionID": sid}); nxt += KA
            try: _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
            except (TimeoutError, OSError) as ex:
                if isinstance(ex, ConnectionError): raise
                continue
            body = c._exact(n) if n else b""
            if m == 1422: got += n
            else: other.append((m, body[:80].decode(errors="replace")))
    except ConnectionError as ex: print(tag, "CONNECTION CLOSED after", round(P - (end - time.time())), "s of phase:", ex); return None
    print(f"{tag}: {got} B, other msgs {other[:4]}"); return got
drain(3, "playing"); send("Pause"); drain(2, "settle")
t = time.time(); g = drain(P, f"paused {P}s ka={KA}")
if g is not None:
    send("Continue"); drain(5, "after Continue")
print("total", round(time.time() - t), "s"); c.close()
