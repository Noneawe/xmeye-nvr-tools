# `xmeye_dvrip.py`: a small DVRIP client library

A single-file, standard-library-only Python client for the protocol described in this folder. It is separate from the standalone scripts in `scripts/` and the analysis tools in `tools/`
(it does not change them) and is meant as a reference implementation and a base for new tools. Python 3.10+. `ffmpeg` is used only for JPEG snapshots.

```python
import datetime as dt, xmeye_dvrip as x

with x.Session("192.168.1.10", 34567, "admin", "secret", keepalive=10) as s:
    print(s.device_time(), s.device_information()["HardDisk"])
    day = dt.date.today()
    files = s.list_files(0, dt.datetime.combine(day, dt.time.min), dt.datetime.combine(day, dt.time.max))
    bitmap = s.record_bitmap(0, day)                       # 1440 ints, one per minute
    pb = x.ByTimePlayback(s, 0, dt.datetime.now() - dt.timedelta(hours=1), dt.datetime.now(), stream_type=0)
    pb.claim(); pb.start()
    for typ, data, ts in pb.frames(trim="gop"): ...        # (frame type, bytes, timestamp tuple or None)
```

## What it contains
| Area | API |
|---|---|
| Session | `Session(host, port, user, password, keepalive=None)`, `send`, `recv`, `recv_json`, `config(name)`, `set_config(name, value)` **(write)**, `close` |
| Recordings | `list_files` (paged), `record_bitmap`, `calendar`, `minute_map`, `device_minute_map`, `day_timeline`, `link_alarms`, `overlay_alarms` |
| Playback | `Playback` (by name), `ByTimePlayback` (channel in header byte 12), `claim/start/pause/resume/locate/speed/stop`, `frames(trim=)`, `play_range` (chains files, prefetches the next one), `Download` |
| Live and media | `Live(session, channel, "main"/"sub")`, `frames`, `to_annexb`, `is_hevc`, `jpeg_from_iframe`, `audio_format`, `audio_pcm`, `write_wav` (G.711), `Talk`, `Session.snapshot` |
| Device | `device_time`, `set_device_time` **(write)**, `device_information`, `storage_info`, `online_users`, `logs`, `ext_record`, `set_ext_record_mode` **(write, dry run by default)** |
| Events | `subscribe_alarms`, `next_alarm`, `subscribe_status`, `status`, `next_status`, `thumbnails`, `thumbnail_pictures` |
| Helpers | `frames`, `stream_frames`, `trim_frames` (cut to the start time, GOP granular), `sofia_hash`, `DvripError(ret)` |

Writes are limited to `set_config`, `set_device_time` and `set_ext_record_mode`; each is documented as a write in its docstring. Read
[configuration.md](configuration.md) before using them. The library never sends reboot, default-config, format or user-management messages.

## Tests
```sh
python -W ignore -I tests/test_xmeye_dvrip.py     # 27 tests against a fake DVRIP server on loopback, no recorder needed
python -I tests/test_playback_frames.py            # frame parser against headers captured from a real playback (payloads zero-filled)
```
Opt-in, read-only tests against your own recorder (nothing is written):
```sh
export XMEYE_HOST=… XMEYE_PORT=34567 XMEYE_USER=… XMEYE_PASSWORD=…
# optional: XMEYE2_HOST XMEYE2_PORT XMEYE2_USER XMEYE2_PASSWORD (a DVR for the thumbnail test)
python -I tests/test_integration.py
```
They check file lists and the day map, a 10-second playback with pause/continue, status pushes, `ExtRecord`, device information, disks, online users, calendar and log.
The unit tests run on every push (GitHub Actions).
