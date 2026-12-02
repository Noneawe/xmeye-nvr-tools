"""Read-only: measure playback speed precisely. For each Fast/Slow Value, regress content time (I-frame timestamps) on wall time.
Usage: live_speed_measure.py CHANNEL [WINDOW_S=30] [ONLY=fast|slow]   Env: XMEYE_HOST, XMEYE_PORT, XMEYE_USER, XMEYE_PASSWORD."""
import os, sys, time, datetime as dt
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from _common import x
ch = int(sys.argv[1]); WIN = float(sys.argv[2]) if len(sys.argv) > 2 else 30; ONLY = sys.argv[3] if len(sys.argv) > 3 else ''; e = os.environ; F = x.FMT
b = dt.datetime.combine(dt.date.today(), dt.time(0, 0)); t0 = b + dt.timedelta(seconds=300); t1 = b + dt.timedelta(seconds=3550)

with x.Session(e["XMEYE_HOST"], int(e["XMEYE_PORT"]), e["XMEYE_USER"], e["XMEYE_PASSWORD"]) as s:
    rec = [f for f in s.list_files(ch, t0, t1) if f.begin <= t0 < f.end][0]
    pb = x.Playback(s, rec, t0, min(t1, rec.end)); pb.claim(); pb.start(); s.sock.settimeout(1)
    buf = bytearray(); marks = []          # (wall, content_seconds, video_frames_so_far)
    vid = 0
    def pump(secs):
        """read for secs, parse complete frames, append I-frame marks"""
        global vid
        end = time.time() + secs
        while time.time() < end:
            try: m, body = s.recv()
            except (TimeoutError, OSError): continue
            if m != 1422: continue
            buf.extend(body); n = 0
            try:
                for ty, f, ts in x.frames(bytes(buf)):
                    n += len(f)
                    if ty in (0xFC, 0xFD, 0xFE): vid += 1
                    if ts: marks.append((time.time(), ts[3] * 3600 + ts[4] * 60 + ts[5], vid))
            except ValueError: pass
            del buf[:n]
    def measure(label):
        pump(4); i0 = len(marks); v0 = vid; w0 = time.time(); pump(WIN); w1 = time.time()
        ms = marks[i0:]
        fps = (vid - v0) / (w1 - w0)
        if len(ms) < 3: print(f"{label:10} too few I-frames ({len(ms)}), video frames/s {fps:5.1f}", flush=True); return
        n = len(ms); mw = sum(m[0] for m in ms) / n; mc = sum(m[1] for m in ms) / n
        slope = sum((m[0] - mw) * (m[1] - mc) for m in ms) / sum((m[0] - mw) ** 2 for m in ms)
        fps = (vid - v0) / (w1 - w0)
        print(f"{label:10} content/wall = {slope:5.2f}x  (I-frames {n}, video frames/s {fps:5.1f})", flush=True)
    def send(act, v): pb._act(x.MSG_PLAY_START, act, {**pb.par, "Value": v})
    pump(5); measure("normal")
    if ONLY != "slow":
        for v in (1, 2, 3, 4): send("Fast", v); measure(f"Fast {v}")
        send("Slow", 0); measure("Slow 0")
    if ONLY != "fast":
        for v in (1, 2, 3, 4): send("Slow", v); measure(f"Slow {v}")
    send("Slow", 0); measure("Slow 0")
    pb.stop()
