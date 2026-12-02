"""Opt-in, READ-ONLY integration tests against your own recorder. No configuration is written.

    export XMEYE_HOST=… XMEYE_PORT=34567 XMEYE_USER=… XMEYE_PASSWORD=…
    # optional second recorder (DVR) for the thumbnail test: XMEYE2_HOST XMEYE2_PORT XMEYE2_USER XMEYE2_PASSWORD
    python3 -I tests/test_integration.py

Uses login, file query, day map, a 10-second by-name playback with pause/continue, status pushes and the device queries.
"""
import importlib.util, os, pathlib, unittest, datetime as dt

root = pathlib.Path(__file__).parent.parent
sp = importlib.util.spec_from_file_location("x", root / "xmeye_dvrip.py")
x = importlib.util.module_from_spec(sp); sp.loader.exec_module(x)
E = os.environ
need = all(k in E for k in ("XMEYE_HOST", "XMEYE_PORT", "XMEYE_USER", "XMEYE_PASSWORD"))


def session(prefix="XMEYE"):
    h, p, u, pw = (E[f"{prefix}_{k}"] for k in ("HOST", "PORT", "USER", "PASSWORD"))
    return x.Session(h, int(p), u, pw, keepalive=10)


@unittest.skipUnless(need, "XMEYE_* environment variables missing")
class Recorder(unittest.TestCase):
    def test_files_and_day_map(self):
        today = dt.date.today()
        with session() as s:
            files = s.list_files(0, dt.datetime.combine(today, dt.time.min), dt.datetime.combine(today, dt.time.max))
            bitmap = s.record_bitmap(0, today)
        self.assertEqual(len(bitmap), 1440)
        for f in files:
            self.assertLessEqual(f.begin, f.end)
        if files: self.assertTrue(any(bitmap))

    def test_playback_pause_continue(self):
        """Play 10 s of a recorded file, pause and continue in the middle: the stream must not break, and the first key frame must be near the start."""
        today = dt.date.today()
        with session() as s:
            files = [f for f in s.list_files(0, dt.datetime.combine(today - dt.timedelta(days=1), dt.time.min), dt.datetime.combine(today, dt.time.max))
                     if (f.end - f.begin).total_seconds() >= 60]
        if not files: self.skipTest("no recording of at least 60 s on channel 0")
        f = files[0]; begin = f.begin + dt.timedelta(seconds=30)
        with session() as s:
            pb = x.Playback(s, f, begin, begin + dt.timedelta(seconds=10))
            pb.claim(); pb.start()
            got = []
            for typ, data, ts in pb.frames():
                got.append((typ, ts))
                if len(got) == 50: pb.pause(); pb.resume()
            pb.stop()
        stamps = [dt.datetime(*ts) for _, ts in got if ts]
        self.assertTrue(stamps)
        self.assertLess(abs((stamps[0] - begin).total_seconds()), 15)       # first key frame within about one GOP of the requested time

    def test_status_push(self):
        with session() as s:
            self.assertTrue(s.status("online"))
            self.assertTrue(s.status("record"))
            self.assertIsNone(s.next_status(0.5))                           # subscription cancelled: nothing more arrives

    def test_ext_record_read(self):
        with session() as s:
            ext = s.ext_record()
            self.assertEqual(len(ext), len(s.config("Record")))
            self.assertTrue({c["RecordMode"] for c in ext} <= {"ClosedRecord", "ConfigRecord", "ManualRecord"})

    def test_device_queries(self):
        today = dt.date.today(); now = dt.datetime.now()
        with session() as s:
            self.assertIn("HardDisk", s.device_information())
            self.assertTrue(s.storage_info())
            self.assertTrue(s.online_users())                               # at least this session
            self.assertIn(today.day, s.calendar(0, today.year, today.month))
            self.assertIsInstance(s.logs(now - dt.timedelta(minutes=5), now, max_pages=1), list)
            self.assertIsInstance(s.device_time(), dt.datetime)


@unittest.skipUnless(all(f"XMEYE2_{k}" in E for k in ("HOST", "PORT", "USER", "PASSWORD")), "XMEYE2_* environment variables missing")
class SecondRecorderThumbnails(unittest.TestCase):
    def test_thumbnail_pictures(self):
        now = dt.datetime.now()
        with session("XMEYE2") as s:
            pics = s.thumbnail_pictures(0, now - dt.timedelta(hours=1), now, count=2)
        if not pics: self.skipTest("no thumbnails in the last hour")
        self.assertTrue(all(j[:2] == b"\xff\xd8" and j[-2:] == b"\xff\xd9" for _, j in pics))


if __name__ == "__main__":
    unittest.main()
