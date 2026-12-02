"""WRITE test (changes camera config, then restores it). Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD. Run only with the owner's approval.
Usage: live_config_write_probe.py CHANNEL NEW_DAYNIGHTCOLOR_INT
Backs up the full Camera.Param.[ch] object to a file first, changes ONLY DayNightColor, reads back, then restores the
original object and verifies it is byte-identical (as JSON). Restore also runs on any error."""
import json, os, sys, time
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import x
ch, new = int(sys.argv[1]), int(sys.argv[2]); name = f"Camera.Param.[{ch}]"; e = os.environ
backup = os.path.join(os.environ.get("BACKUP_DIR", "."), f"backup_{name.replace('[','').replace(']','')}.json")

def put(s, obj):
    s.send(1040, {"Name": name, "SessionID": s.sid_str, name: obj}); r = s.recv_json(); return r.get("Ret")

with x.Session(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), e["XMEYE_USER"], e["XMEYE_PASSWORD"]) as s:
    orig = s.config(name); json.dump(orig, open(backup, "w"), indent=1)
    print("backup saved:", backup, "| DayNightColor now", orig["DayNightColor"])
    changed = dict(orig); changed["DayNightColor"] = "0x%08X" % new
    try:
        print("set Ret:", put(s, changed)); time.sleep(1.5)
        back = s.config(name)
        diff = {k: (orig.get(k), back.get(k)) for k in set(orig) | set(back) if orig.get(k) != back.get(k)}
        print("after write, differing fields:", diff)
    finally:
        print("restore Ret:", put(s, orig)); time.sleep(1.5)
        final = s.config(name)
        print("restored identical to original:", json.dumps(final, sort_keys=True) == json.dumps(orig, sort_keys=True))
