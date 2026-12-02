"""Read-only: OPFileQuery on Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD. Env: XMEYE_HOST/PORT/USER/PASSWORD. Prints no credentials/host."""
import os, sys, json, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d
ch = int(sys.argv[1]) if len(sys.argv) > 1 else 0
st = sys.argv[2] if len(sys.argv) > 2 else "0x00000000"
day = dt.date.today()
with d.Client(os.environ["XMEYE_HOST"], int(os.environ["XMEYE_PORT"])) as c:
    c.login(os.environ["XMEYE_USER"], os.environ["XMEYE_PASSWORD"])
    c.send(1440, {"Name": "OPFileQuery", "SessionID": f"0x{c.sid:08X}", "OPFileQuery": {
        "BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59", "Channel": ch,
        "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": st, "Type": "h264"}})
    r = c.recv_json()
files = r.get("OPFileQuery", [])
print("Ret", r.get("Ret"), "n", len(files), "keys", sorted(r))
for f in files[:3]: print(json.dumps(f))
