# Protocol tools

Tools for studying the DVRIP protocol on your own recorder and for comparing a real client's traffic with the reference library
[`xmeye_dvrip.py`](../xmeye_dvrip.py). They complement the task-oriented scripts in [`scripts/`](../scripts) (snapshots, downloads, alarm listener).
Python 3.10+, standard library only (`dvrip_pcap.py` also needs `tshark`).

**Credentials come from the environment**, never from the command line or the source:

```
export XMEYE_HOST=… XMEYE_PORT=34567 XMEYE_USER=… XMEYE_PASSWORD=…
```

Everything is **read-only** except `live_config_write_probe.py`, which is marked as a write test, restores the original value and should be run only
on a recorder you own, with a camera you can afford to see change for a moment. None of the tools reboots, formats, resets or deletes anything.

## Offline analysis

| Tool | What it does |
|---|---|
| `dvrip_pcap.py FILE [--port 34567] [--hist] [--dump MSGID,…]` | Splits a PCAP/PCAPNG capture (via `tshark`) into DVRIP messages, names them by message id, prints a histogram or dumps selected messages. Passwords, session ids and serial numbers are redacted unless `--no-redact` is given. Use it to compare what a real client sends with what the library sends. |
| `config_diff.py OLD.json NEW.json` | Shows which config paths changed between two `config_dump.py` files. |

## Configuration

| Tool | What it does |
|---|---|
| `config_dump.py OUT.json [--prefix XMEYE\|DVR] [--names FILE]` | Reads config groups and writes them to one JSON file. Addresses, names and credentials are masked. The default list of groups is in `config_names.txt`; give your own with `--names`. Run it before and after changing a setting in the vendor app, then diff the two files to learn which group and field the setting lives in. |

## Live probes (read-only)

Each probe opens its own session(s), prints what it saw (return codes, frame counts, timings) and no credentials. Channel numbers are 0-based.

| Tool | Question it answers |
|---|---|
| `live_query_probe.py [CH] [STREAM_MASK]` | What does the file search return for today (count and first entries)? |
| `live_mask_probe.py CH` | How does the `StreamType` mask change which files the search returns (main/sub files, name suffixes)? |
| `live_playback_probe.py CH OUT.bin [SECONDS]` | What messages and frame sizes does a by-name playback send? Saves the raw stream. |
| `live_seek_probe.py CH [LEN,…]` | Where does playback start when a window begins in the middle of a file (first key frame time per window length)? |
| `live_bytime_probe.py CH OFFSET LEN` | Which `OPPlayBack` field variants make a by-time playback work (the channel goes in header byte 12)? |
| `live_boundary_probe.py CH BEFORE AFTER` | What happens when a window crosses from one recording file into the next? |
| `live_pause_probe.py CH PAUSE RESUME` | Which action names pause and resume playback (`Pause` / `Continue`; `Resume` is rejected)? |
| `live_pause_continuity_probe.py CH` | Is the content after Pause/Continue identical to straight playback? |
| `live_longpause_probe.py CH PAUSE_S KEEPALIVE_S` | Does a long pause survive with and without keep-alive? |
| `live_speed_measure.py CH [WINDOW_S] [fast\|slow]` | How fast does each Fast/Slow level really play (regression of key-frame time on wall time)? |
| `live_multi_playback_probe.py N LEN [OFFSET] [CHANNELS]` | Does the recorder serve several channels' playbacks at once, one session per channel? |

## Write test

| Tool | What it does |
|---|---|
| `live_config_write_probe.py CH NEW_DAYNIGHTCOLOR` | Backs up `Camera.Param.[CH]`, changes only `DayNightColor`, reads it back, restores the original object and verifies it is identical. Restoring also runs on errors. Ask the owner first. Set `BACKUP_DIR` to choose where the backup file goes. |

`_common.py` loads the library and gives the raw-socket probes a client that connects first and logs in on demand.
