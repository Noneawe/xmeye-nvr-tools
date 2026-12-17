# XMEye NVR/DVR — standalone tools

Standalone Python scripts for talking directly to NVR/DVR devices on the
XMEye firmware family (also known as NetSurveillance, Sofia, or DVRIP — TCP
port 34567), outside of Home Assistant. Recon tools, live monitoring, and
archive/snapshot retrieval.

This is the companion repo to
**[ha-xmeye-nvr](https://github.com/Noneawe/ha-xmeye-nvr)**, the Home
Assistant integration for the same device family. That integration
deliberately ships with no archive-download or scheduled-snapshot features,
to stay focused on live monitoring — the scripts here fill that gap for
anyone who wants CLI tools instead (or in addition).

Deep protocol notes shared with the integration (channel-numbering quirks,
login/hash details, known firmware limitations) live in
[ha-xmeye-nvr's `PROTOCOL_NOTES.md`](https://github.com/Noneawe/ha-xmeye-nvr/blob/main/PROTOCOL_NOTES.md)
rather than being duplicated here.

## The xvr-eye client family

The same protocol work powers ready-made viewer apps for several platforms.
They are read-only clients for XMEye/DVRIP recorders (AGPL-3.0):

| Platform | App | Download |
|---|---|---|
| Android phone / tablet | [**xvr-eye**](https://github.com/Noneawe/xvr-eye) | [Releases](https://github.com/Noneawe/xvr-eye/releases) (APK) |
| Android TV / Google TV (remote control) | [**xvr-eye-tv**](https://github.com/Noneawe/xvr-eye-tv) | [Releases](https://github.com/Noneawe/xvr-eye-tv/releases) (APK) |
| Linux and Windows 10/11 desktop (Qt 6) | [**xvr-eye-desktop**](https://github.com/Noneawe/xvr-eye-desktop) · [website](https://noneawe.github.io/xvr-eye-desktop/) | [Releases](https://github.com/Noneawe/xvr-eye-desktop/releases) |
| Home Assistant | [**ha-xmeye-nvr**](https://github.com/Noneawe/ha-xmeye-nvr) | HACS custom repository |

This repository is the command-line and protocol side: the reference client, the
protocol documentation and the PCAP/probe tools that the apps were checked against.

## What's new

- **Protocol documentation** in [`docs/`](docs/README.md): playback and seek, the per-minute day map, main/sub streams, live media and audio, thumbnails,
  configuration reads and writes, accounts and rights, device status and clock.
- **Reference client** [`xmeye_dvrip.py`](xmeye_dvrip.py) with 27 offline tests, read-only integration tests and CI.
- **Protocol tools** in [`tools/`](tools/README.md): PCAP analyser, config dump and diff, and eleven live probes (playback, seek, pause, speed, multi-channel).
- **Android viewer** (private project) built on the same findings: day timeline, multi-camera playback, seek and speed, thumbnails, 15 languages.

## Repository layout

| Path | Contents |
|---|---|
| `scripts/` | Task-oriented command-line scripts: discovery, live monitoring, snapshots, archive download |
| `tools/` | Protocol analysis: PCAP analyser, config dump/diff, live probes |
| `xmeye_dvrip.py`, `tests/` | Reference client library and its tests |
| `docs/` | Protocol documentation |

## Protocol documentation

The [`docs/`](docs/README.md) folder documents the DVRIP protocol for anyone who wants to build a client or extend these tools: wire format and
return codes, playback and seek (`Locate`, speed, by-time playback, download), the per-minute day map and calendar, live streams and the frame
container, audio and two-way talk, thumbnails, safe configuration reads and writes (what a recorder really stores), accounts and rights, device
status, push events, clock and time zone, and a list of open questions. Each statement says whether it was verified on a live recorder.


## Python library and tests

[`xmeye_dvrip.py`](xmeye_dvrip.py) is a single-file, standard-library-only DVRIP client (login, config, file search, day map, playback by name or time,
seek, speed, download, live, audio, alarms, status pushes). It has 27 unit tests against a fake recorder (no hardware needed) and opt-in read-only
integration tests for your own recorder. See [docs/library.md](docs/library.md).

## Protocol tools

[`tools/`](tools/README.md) holds a PCAP analyser (`dvrip_pcap.py`), a config dump/diff pair, and read-only live probes for playback, seek, pause, speed and
multi-channel behaviour, all built on the library. Credentials are read from `XMEYE_*` environment variables.

## Requirements

- Python 3.10+
- Most scripts use only the standard library.
- Scripts that decode video frames (see table below) need
  [PyAV](https://pyav.org/) and Pillow:

  ```
  pip install -r requirements.txt
  ```

All scripts in `scripts/` take `--host`/`--user`/`--password` on the command line — none
of them have credentials or IPs hardcoded. Run any script with `--help` for
its full option list; each also has a detailed module docstring explaining
what it does and why.

## Where to start

- **New/unknown device?** Run `identify_nvr.py` first (port scan + login +
  device info), then `rtsp_probe.py` to find a working RTSP URL.
- **Want periodic snapshots from archived footage** (e.g. one photo every
  minute for a time range)? Use `periodic_snapshots.py`.
- **Want photos from right after each motion/alarm event?** Use
  `alarm_snapshots.py` — it finds alarm recordings for a day/channel and
  pulls a burst of snapshots starting at the moment each one ends.
- **Want to watch alarms happen live** (motion/face/person detection, as
  they're pushed by the device)? Use `alarm_listen.py`.

## All scripts

| Script | Category | What it does | Extra deps |
|---|---|---|---|
| `identify_nvr.py` | Discovery | Port scan + HTTP banner grab + DVRIP login + `SystemInfo` dump. Start here for any new device. | — |
| `rtsp_probe.py` | Discovery | Tries a list of known RTSP URL conventions (XMEye/Dahua/Hikvision/ONVIF-style) against the device and reports which one(s) return a valid stream. | — |
| `channel_status.py` | Discovery | Dumps `NetWork.ChnStatus` (per-channel Connected/Offline/NoConfig) and `ChannelTitle` (configured channel names). Useful to see which channels actually have cameras attached. | — |
| `snapshot_probe.py` | Discovery (dead end, documented) | Tries the dedicated `OPSNAP` snapshot command. On the devices this was built against, it's blocked by the firmware (`Ret=108`) regardless of account permissions — kept as a documented negative result, and as a template for testing whether your own device's firmware supports it. | — |
| `concurrent_sessions_test.py` | Discovery | Runs status polling, alarm listening, and RTSP probing in parallel for a while, to confirm your device tolerates multiple simultaneous DVRIP/RTSP connections without one blocking another (relevant if you're also running the Home Assistant integration against the same device). | — |
| `alarm_listen.py` | Live monitoring | Subscribes to push alarm events (`AlarmSet`/`AlarmInfo`) and prints them as they happen — motion, face, person detection, with channel and start/stop status. Runs in the foreground until interrupted. | — |
| `opmonitor_probe.py` | Live monitoring | Pulls raw video via the native `OPMonitor` protocol (the same mechanism the official Windows client uses) instead of RTSP. Mostly useful as a reference/fallback if RTSP misbehaves on a given device. | — |
| `rtsp_record.py` | Live monitoring | Records N seconds from an RTSP URL to a file (remux, no re-encoding) and reports which streams/codecs were actually found — handy for confirming a stream works end-to-end after `rtsp_probe.py` finds a candidate URL. | `av`, `pillow` |
| `snapshot_from_opmonitor.py` | Snapshot | One live snapshot via `OPMonitor` (works even on devices where `OPSNAP` is blocked). | `av`, `pillow` |
| `periodic_snapshots.py` | Snapshot | One JPEG every N minutes/seconds, from **archived** recordings (not live), for a given channel/date/time-window. The main tool for building a timelapse or periodic record after the fact. | `av`, `pillow` |
| `alarm_snapshots.py` | Snapshot | Finds every alarm recording for a channel/day and pulls a burst of JPEGs starting at the moment each one ends, at a configurable interval (e.g. one every 5 seconds for 30 seconds after). Reuses `periodic_snapshots.py`'s decoding logic — keep both files together. | `av`, `pillow` |
| `alarm_photos.py` | Snapshot | Given a specific recording file (from `playback_download.py`'s search), pulls N photos at fixed intervals from within it. Lower-level building block; `alarm_snapshots.py` is the easier way to get "photos after an alarm" for a whole day. | `av`, `pillow` |
| `daily_timelapse.py` | Snapshot (superseded) | The original fixed-1-minute-step version of `periodic_snapshots.py`, for a full day. Kept for reference; `periodic_snapshots.py` does the same thing with a configurable step and time window. | `av`, `pillow` |
| `playback_download.py` | Archive | Searches recordings (`OPFileQuery`) and downloads a specific file's raw stream to disk. The lower-level tool the snapshot scripts above are built on. | — |

## A note on patience

Archive playback on these devices can be **very slow and bursty** — transfers
with gaps of tens of seconds between chunks are normal, not a hang. The
scripts here are written with that in mind (generous timeouts, resumable
runs that skip already-downloaded output, retry-on-disconnect where it
matters). Don't assume something is broken just because it's slow; let it
run.

## License

[GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0). Any version you distribute, or offer to users over a network, must be released
under the same license with its complete source code; it cannot be used in closed-source projects. Copies obtained earlier under the MIT license
remain MIT for those versions; the AGPL applies to this and later versions.
