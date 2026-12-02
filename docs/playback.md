# Playback, seek, download and timelines

## Find recordings: `OPFileQuery` (1440 / 1441)
```json
{"Name":"OPFileQuery","SessionID":"0x…","OPFileQuery":{
  "BeginTime":"2026-11-05 00:00:00","EndTime":"2026-11-05 23:59:59","Channel":0,
  "DriverTypeMask":"0x0000FFFF","Event":"*","StreamType":"0x00000000","Type":"h264"}}
```
Reply: `OPFileQuery` = list of `{FileName, BeginTime, EndTime, FileLength (hex), DiskNo, SerialNo}`.

- **Page size is 64.** To get more, query again from the last `BeginTime` and drop duplicates.
- `Event` letters: `R` regular, `M` motion, `A` alarm, `H` manual, `K` key, `*` all (`R A M C H I S F N K G P` are defined; a recorder only produces the ones it supports, and a letter with no recordings gives `Ret 119`, which is not an error). The tested recorders produced only `R` and `M`. A file name ends with its event tag, for example `[M]`.
- `StreamType` is a **mask**: `0x00000000` main-stream files, `0x00000001` sub-stream files, `0x00000002` both. Sub-stream files are separate files with the normal name pattern.
- `Type` is the file extension: `h264` for video, `jpg` for pictures (a recorder with no stored pictures answers `Ret 119`).
- Files are contiguous in time in the observed data (the end time of one is the begin time of the next). Files that cross midnight appear in the lists of both days.
- A motion alarm (video motion or human detection) produces a plain `[M]` file; the file name does not say which detector fired. The detector type is known only from the push alarm ([device-status.md](device-status.md)); the `[M]` file starts 0–1 s after the alarm second.

## Day map and calendar
A cheap overview of a whole day in one request:

| Message | Body | Reply |
|---|---|---|
| **1444 / 1445** | `OPFileQuery{BeginTime, EndTime, HighChannel:0, LowChannel:1<<channel, HighStreamType:"0x00000000", LowStreamType:"0x00000000", Sync:0, Type:"h264", Event:"*"}` | binary: `u32` channel count, `u32` channel index, then **720 bytes = 1440 four-bit values** (low nibble = even minute, high nibble = odd minute) |
| **1490 / 1491** | the same keys in JSON | `ByTimeInfo[{cRecordBitMap: <base64 of the same 720 bytes>, iChannel}]` |

- **Channel is a bit mask** (`LowChannel = 1 << channel`); the plain `Channel` key is ignored by these two messages.
- A value is 0 (nothing), 1 (regular recording) or 3 (recording with an event/motion). **Bit 0 is set for any minute covered by a file of any kind; bit 1 marks motion.**
- A file covers the minutes from its begin minute up to, but not including, its end minute. Files of 2 s or less (or 7201 s and more) are ignored by the device. The motion bit is never set outside minutes covered by an `M` file.
- Use the device map for a fast overview (about 1.1 KB per channel and day, no paging) and the file list for names and exact times. Rebuilding a map from the file list gives the same "recorded" bit; do not compare the motion bits one to one.
- **Calendar `1446 / 1447`:** `OPSCalendar{Event, FileType, Month, Year, Channel}` → `OPSCalendar{Mask}`; bit 0 = day 1. Useful to mark days with recordings.
- When nothing is recorded the reply is an empty body (a client should treat it as `Ret 119`).

## Play: claim, then start (`1424`, `1420`)
```json
{"Name":"OPPlayBack","SessionID":"0x…","OPPlayBack":{"Action":"Claim",
  "StartTime":"2026-11-05 10:00:00","EndTime":"2026-11-05 10:30:00",
  "Parameter":{"PlayMode":"ByTime","FileName":"09_2026-11-05 10:00:00","StreamType":0,"Value":0,"TransMode":"TCP",
               "IntelligentPlayBackEvent":"","IntelligentPlayBackSpeed":5000}}}
```
Reply `Ret 100`. Then send the same body with `"Action":"Start"` in message **1420** (no JSON reply). Data arrives in **1422** messages (32768-byte chunks); a zero-length message ends the stream. The data is the same frame container as live view ([live-and-media.md](live-and-media.md)).

| | `ByName` | `ByTime` |
|---|---|---|
| Selects by | `FileName` taken from the file list | `StartTime` / `EndTime`; the stream **continues across file boundaries** |
| Channel | implied by the file | **header byte 12** of the claim and of every control message; the JSON `Channel` and the `<NN>_` prefix of `FileName` are ignored |
| `StreamType` | ignored (use the sub-stream file name) | numeric: `0` main, `1` sub (see below) |

Pace is throttled to about real time. The first I-frame carries the timestamp ([live-and-media.md](live-and-media.md)).

## Control actions (message 1420, no reply)
| `Action` | Meaning |
|---|---|
| `Start` | begin streaming after the claim |
| `Stop` | end |
| `Pause`, `Continue` | pause and resume. There is no `Resume`. The resumed stream is byte-identical to an uninterrupted one |
| `Locate` | **seek inside the session**: new `StartTime`/`EndTime`, same `Parameter`; the stream restarts at the key frame at or before the target, forwards or backwards, without a new session. Use it within the same recording; use a new session for another channel |
| `Fast`, `Slow` | speed: `Fast` = index 4 + `Value`, `Slow` = 4 − `Value`, `Value` 1..4. Measured rates: slow 1 ≈ 0.5×, fast 1 / 3 / 4 ≈ 2× / 5× / 11× |
| `DownloadStart`, `DownloadStop`, `DownloadPause`, `DownloadContinue` | download mode ([below](#download)) |

### Seek behaviour a client must handle
- After `Locate` (or a new claim with a new start time) the first key frame lands **before the target**, by an amount that depends on the channel: from about 0 to 1 s late on some channels up to about **11 s early** on others. Always **drop frames whose timestamp is earlier than the target** (only I-frames carry a time, so the cut is key-frame granular and the position can be extrapolated from the last I-frame).
- A start time outside the real extent of a file gives `Ret 100` and an immediate empty stream. Take times from the file list or day map.
- A window shorter than about 6–10 s sometimes ends immediately. Ask for at least 10 s.
- The capability flag `SupportPlayBackExactSeek` is true on the tested recorders, but no parameter was found that makes `Locate` frame-exact.
- There is **no frame-step command**; step in the client from decoded frames.
- Multi-camera playback: one connection per channel, all started at the same time. When switching channel at the same time of day, extrapolate the playback position and start the new connection there. A channel that has no recording at that minute reports it in the day map.

## Main and sub stream in playback
- A sub stream exists in playback only on a channel whose **`ExtRecord`** config has `RecordMode` = `ConfigRecord`. `ClosedRecord` means it is not recorded. Check the file list with `StreamType` mask `0x1` before relying on it.
- On a channel that records the sub stream, `ByTime` with `StreamType` `1` returns the sub stream (observed: a first I-frame of 74 KB against 326 KB for the main stream; both contain audio). On a channel that does not record it, `1` returns an empty stream.
- Switching `ExtRecord` to `ConfigRecord` on the NVR made sub-stream files appear within seconds. On the tested DVR the write was accepted (`Ret 100`) but no sub-stream recording appeared in five minutes.
- Stream indices `3`, `4`, `5` are aliases of `1` in the vendor client; `2` is the third encode stream (neither recorder had one, and the device answered with main data). Check `EncodeCapability` before using it.

## Download
After a claim, `DownloadStart` in message 1420 streams the selected window as **1426** messages (32768 bytes each, zero length = end).
- The window is cut **by bytes**: the first chunk starts in the middle of a frame and the data ends with `0xFF` padding, so a parser must resynchronise on the frame prefix.
- It is fast: roughly 7–10× real time (a 30 s window in 1.5–5.5 s). The clip covers about the requested window; the first key frame may be up to one GOP earlier, and an early end was seen once (about 20 s of 30 s).
- Use `ByName` with a file from the list, or the by-time claim, then trim by timestamps.
