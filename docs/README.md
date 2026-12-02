# DVRIP / XMEye protocol notes

Developer documentation for the DVRIP protocol (TCP port 34567) spoken by XMEye / NetSurveillance / Sofia recorders. It extends the notes in
[ha-xmeye-nvr's `PROTOCOL_NOTES.md`](https://github.com/Noneawe/ha-xmeye-nvr/blob/main/PROTOCOL_NOTES.md) (login, hash, channel numbering) with everything needed to build a
full client: playback and seek, timelines, live streams and audio, thumbnails, configuration reads and writes, accounts, device status and clock.

Everything here was checked against real recorders: a 10-channel NVR (H.265, IP cameras) and an 8-channel DVR (H.264, analog cameras), one firmware each.
Behaviour on other firmwares may differ; when you find a difference, please open an issue or a pull request.

| Document | What it covers |
|---|---|
| [wire-format.md](wire-format.md) | Header, JSON bodies, sessions, keep-alive, return codes, channel addressing, message-id table |
| [playback.md](playback.md) | Finding recordings, play by name or by time, seek, pause, speed, download, day map and calendar, main/sub streams |
| [live-and-media.md](live-and-media.md) | Live streams, stream types, frame container, audio, two-way talk, snapshots and thumbnails |
| [configuration.md](configuration.md) | Reading and writing config groups safely, what persists, encode settings, sub-stream recording, network groups, rights needed |
| [accounts-and-rights.md](accounts-and-rights.md) | Users, groups, rights, password forms, what was run live |
| [device-status.md](device-status.md) | Device info, disks, channel status, online users, logs, push alarms and status pushes, clock and time zone, camera abilities |
| [library.md](library.md) | The `xmeye_dvrip.py` reference client and its tests |
| [open-questions.md](open-questions.md) | What is still unknown, and operations that are deliberately avoided |

## Conventions
- **Verified**: observed on a live recorder (with the measured values). **Likely**: deduced from names, symmetry or the vendor's client behaviour, not observed. **Unknown**: not established.
- Channel numbers are 0-based on the wire. Times are the recorder's local clock, `YYYY-MM-DD HH:MM:SS`, without time zone.
- Examples never contain credentials, addresses or serial numbers.
- Write operations are marked. Several of them can lock you out of a recorder or change its behaviour; read [configuration.md](configuration.md) before sending one.
