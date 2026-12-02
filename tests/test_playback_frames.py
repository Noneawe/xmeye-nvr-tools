"""Frame parser against headers captured from a real NVR playback (payloads zero-filled, no video content)."""
import importlib.util, json, pathlib, unittest
root = pathlib.Path(__file__).parent
sp = importlib.util.spec_from_file_location("fr", root.parent / "xmeye_dvrip.py")
fr = importlib.util.module_from_spec(sp); sp.loader.exec_module(fr)


class T(unittest.TestCase):
    def test_captured_headers(self):
        meta = json.loads((root / "fixtures" / "playback_frames_headers.json").read_text())
        stream = b"".join(bytes.fromhex(m["hdr"]) + bytes(m["size"] - len(m["hdr"]) // 2) for m in meta)
        out = list(fr.frames(stream))
        self.assertEqual(len(out), len(meta))
        self.assertEqual([x[0] for x in out], [m["type"] for m in meta])
        self.assertEqual(out[0][2], (2026, 11, 5, 0, 0, 0))   # first I-frame = requested StartTime


if __name__ == "__main__":
    unittest.main()
