#!/usr/bin/env python3
"""Read-only dump of config groups to a JSON file, with sensitive values masked.
Usage: config_dump.py OUT.json [--prefix DVR|XMEYE] [--names names.txt]
Env (or .env): <PREFIX>_IP/_HOST, _PORT, _USER, _PASS/_PASSWORD. Default names: tools/config_names.txt."""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import xmeye_dvrip as x

SENSITIVE = re.compile(r"pass|pwd|secret|token|serial|sn$|uuid|mac|addr|ip$|host|user|name$|email|mail|url|cloud", re.I)
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
HEX_IP = re.compile(r"^0x[0-9a-fA-F]{8}$")

def mask(v, key=""):
    if isinstance(v, dict): return {k: mask(i, k) for k, i in v.items()}
    if isinstance(v, list): return [mask(i, key) for i in v]
    if isinstance(v, str) and (SENSITIVE.search(key) or IPV4.search(v)): return "<masked>" if v else v
    return v

def names_default():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config_names.txt")
    return sorted({l.strip() for l in open(p, encoding="utf-8") if l.strip() and not l.startswith("#")} | {"ExtRecord"})  # ExtRecord: sub-stream record settings (not VMS-probed)

def load_env(path):
    if os.path.exists(path):
        for l in open(path):
            if "=" in l and not l.lstrip().startswith("#"):
                k, v = l.strip().split("=", 1); os.environ.setdefault(k, v.strip("\"'"))

def main():
    a = argparse.ArgumentParser(); a.add_argument("out"); a.add_argument("--prefix", default="DVR"); a.add_argument("--names")
    o = a.parse_args()
    load_env(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
    g = lambda *s: next(os.environ[p + k] for k in s for p in [o.prefix + "_"] if p + k in os.environ)
    names = [l.strip() for l in open(o.names)] if o.names else names_default()
    s = x.Session(g("IP", "HOST"), int(g("PORT")), g("USER"), g("PASS", "PASSWORD"), timeout=8, keepalive=10)
    res = {}
    for n in names:
        try: res[n] = mask(s.config(n), n)
        except x.DvripError as e: res[n] = {"_error": str(e).split(" Ret=")[-1][:60]}
        except Exception as e: res[n] = {"_error": type(e).__name__}; break
    json.dump(res, open(o.out, "w"), indent=1, sort_keys=True)
    print(len(res), "groups,", sum("_error" in v for v in res.values() if isinstance(v, dict)), "errors")

if __name__ == "__main__": main()
