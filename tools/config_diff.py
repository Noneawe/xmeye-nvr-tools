#!/usr/bin/env python3
"""Diff two config_dump.py files: prints changed paths (old -> new)."""
import json, sys

def walk(a, b, p=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)): yield from walk(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{p}.{k}" if p else k)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (u, v) in enumerate(zip(a, b)): yield from walk(u, v, f"{p}[{i}]")
    elif a != b: yield p, a, b

def diff(a, b): return list(walk(a, b))

if __name__ == "__main__":
    for p, u, v in diff(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))): print(f"{p}: {json.dumps(u)[:80]} -> {json.dumps(v)[:80]}")
