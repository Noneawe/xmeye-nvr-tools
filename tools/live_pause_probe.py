"""Read-only experiment: pause/resume actions inside OPPlayBack(1420). Action names are HYPOTHESES (no prior art).
Usage: live_pause_probe.py CHANNEL PAUSE_ACTION RESUME_ACTION   Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD."""
import os, sys, struct, time, json, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d
e, ch, PA, RA = os.environ, int(sys.argv[1]), sys.argv[2], sys.argv[3]; F = "%Y-%m-%d %H:%M:%S"; day = dt.date.today()
c = d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), timeout=10); c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
       "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": "0x00000000", "Type": "h264"}})
a = c.recv_json()["OPFileQuery"][0]; b = dt.datetime.strptime(a["BeginTime"], F)
t0, t1 = (b + dt.timedelta(seconds=600)).strftime(F), (b + dt.timedelta(seconds=660)).strftime(F)
par = {"PlayMode": "ByName", "FileName": a["FileName"], "StreamType": 0, "Value": 0, "TransMode": "TCP"}
def send(x): c.send(1424 if x == "Claim" else 1420, {"Name": "OPPlayBack", "SessionID": sid, "OPPlayBack": {"Action": x, "Parameter": par, "StartTime": t0, "EndTime": t1}})
def phase(label, secs):
    """read for secs, report bytes of 1422 data and any other messages"""
    end = time.time() + secs; got = 0; per = [0] * secs; t_0 = time.time(); other = []; c.sock.settimeout(0.5)
    while time.time() < end:
        try: _, _, _, _, m, n = struct.unpack(d.HDR, c._exact(d.HDR_LEN))
        except (TimeoutError, OSError): continue
        body = c._exact(n) if n else b""
        if m == 1422: got += n; per[min(secs - 1, int(time.time() - t_0))] += n
        else: other.append((m, body[:150].decode(errors="replace")))
    print(f"{label:>10}: {got:8d} B data, per-second {per}, other msgs {other}")
send("Claim"); print("claim", c.recv_json().get("Ret")); send("Start")
phase("playing", 3); send(PA); phase("after " + PA, 4); send(RA); phase("after " + RA, 4)
send("Stop"); phase("after Stop", 2); c.close()
