"""Read-only OPFileQuery StreamType-mask sweep. Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD. Usage: live_mask_probe.py CHANNEL"""
import os, sys, datetime as dt, collections, re
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import d
e, ch = os.environ, int(sys.argv[1]); day = dt.date.today()
masks = ["0x00000000"] + [f"0x{1 << i:08X}" for i in range(0, 8)] + ["0x00000003", "0x00000007", "0x0000FFFF", "0xFFFFFFFF"]
base = None
with d.Client(e["XMEYE_HOST"], int(e["XMEYE_PORT"])) as c:
    c.login(e["XMEYE_USER"], e["XMEYE_PASSWORD"]); sid = f"0x{c.sid:08X}"
    for m in masks:
        c.send(1440, {"Name": "OPFileQuery", "SessionID": sid, "OPFileQuery": {"BeginTime": f"{day} 00:00:00", "EndTime": f"{day} 23:59:59",
               "Channel": ch, "DriverTypeMask": "0x0000FFFF", "Event": "*", "StreamType": m, "Type": "h264"}})
        r = c.recv_json(); fs = r.get("OPFileQuery", []); names = {f["FileName"] for f in fs}
        if base is None: base = names
        tags = collections.Counter(re.findall(r"\[([A-Z])\]", " ".join(names)))
        print(m, "Ret", r.get("Ret"), "n", len(fs), "same_as_0x0", names == base, "new", len(names - base), dict(tags),
              "suffix_n", sorted({re.search(r"\]\[(\d+)\]", n).group(1) for n in names if re.search(r"\]\[(\d+)\]", n)}))
