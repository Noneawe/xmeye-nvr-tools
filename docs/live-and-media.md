# Live streams, frames, audio, talk, snapshots and thumbnails

## Live view: `OPMonitor` (1413 claim, 1410 start, data in 1412)
```json
{"Name":"OPMonitor","SessionID":"0x…","OPMonitor":{"Action":"Claim",
  "Parameter":{"Channel":0,"CombinMode":"NONE","StreamType":"Main","TransMode":"TCP"}}}
```
Send `Claim` (1413, reply `Ret 100`), then `Start` (1410). Frames arrive in 1412 messages on the same socket; `Stop` ends it. After a stop, unread data may still be queued on the socket, so use a fresh connection for the next stream.

| Live `StreamType` string | Playback index | Meaning |
|---|---|---|
| `Main` | 0 | main stream |
| `Extra1` | 1 | sub stream (used by most viewers) |
| `Third` | 2 | third stream; neither tested recorder has one |
| `Fourth`, `Jpeg` | 3, 4 | defined by the vendor client |

Always available: main and sub live on every online channel. Sub streams are usually small (for example 640×480 against 2560×1440 main) and are the right choice for grids and thumbnails.

### Display aspect of sub streams
Many sub streams are **stored 4:3 (704×576 `D1`) although the picture is 16:9**, so a viewer must stretch them to the main stream's aspect.
- Read the main stream's resolution **name** from `NetUse.DigitalEncode.[ch]` → `[0].MainFormat.Video.Resolution` ([configuration.md](configuration.md)). Names seen: 16:9 `720P`, `1080P`, `1080N`, `3M`, `4M`, `6M`, `8M`, `4K`; 4:3-class `D1`, `CIF`, `VGA`, `HD1`, `960P`, `1_3M`.
- Recorders that do not expose that config (the tested DVR): decode the first key frame of the main stream and use its picture size (read the decoder's output format and crop rectangle). One short main-stream session per channel is enough; cache the result.

## Frame container
The data of live, playback and download is one stream of frames, each starting with `00 00 01 <type>`:
- **Key frames** (types `0xFC` and `0xFE` are both key frames in the Android viewer's parser): a 16-byte header, then an Annex-B access unit with parameter sets. The header holds a **packed timestamp** (u32 at offset 8 of the frame): year−2000 in bits 26+, month at bit 22, day at 17, hour at 12, minute at 6, second at 0. The timestamp is the recorder's local clock. It is checked against requested playback times.
- **Frame lengths:** a key frame has a 16-byte header with a u32 payload length at offset 12 (frame size = 16 + length); a delta frame (`0xFD`) has an 8-byte header with a u32 length at offset 4; an audio frame (`0xFA`, also `0xF9`) has an 8-byte header with a u16 length at offset 6. Anything else at a frame boundary means the stream is out of sync (a download starts mid-frame and ends with `0xFF` padding, so resynchronise on `00 00 01`).
- **Delta frames** carry no timestamp; the last key frame's time is the only clock. A viewer that needs the current position extrapolates from it.
- **Audio** (type `0xFA`): `00 00 01 FA | codec u8 | rate index u8 | payload length u16 LE | payload`. Codec `14` = G.711 A-law, `10` = G.711 µ-law. The rate index is 1-based into `[4000, 8000, 11025, 16000, 20000, 22050, 32000, 44100, 48000]`.
- On both tested recorders audio is **G.711 A-law, 8000 Hz, 320-byte payloads (40 ms), about 24–25 frames/s**. Decoded duration matches wall time. Audio frames carry no timestamp of their own.
- The video codec (H.264 or H.265) is found from the first NAL type: a VPS (type 32) means H.265.
- Hardware decoders (for example Android MediaCodec) accept the Annex-B key frame directly; start decoding at a key frame and drop earlier frames.

## Two-way talk
`OPTalk` Claim **1434**, Start **1430**, data **1432** (8-byte `0xFA` header `0E 02 40 01` + 320 bytes G.711 A-law), Stop **1430**:
```json
{"Name":"OPTalk","SessionID":"0x…","OPTalk":{"Action":"Claim","AudioFormat":{"BitRate":0,"EncodeType":"G711_ALAW","SampleBit":8,"SampleRate":8},"Channel":3}}
```
`Channel` is sent only when talking to a camera behind an NVR. Claim and start were accepted on every online channel; while a talk session is open the device pushes audio back in **1433** messages. Whether a speaker is fitted is not reported: `ChannelSystemFunction.[ch]` → `SupportIPCTalk` says the talk path is supported, not that there is a speaker; `SupportSetVolume` marks channels with a volume control. Whether any sound is audible is **unknown**.

## Snapshots
- **Best method: decode the first live key frame.** It takes 0.3–0.8 s and gives the full stream resolution.
- `OPSNAP` (1560 / 1561) returns a JPEG split over several messages (total and current packet in header bytes 12/13). It worked twice, then failed repeatedly (`Ret 108` after 6 s, or no reply) on the tested NVR. Treat it as unreliable.

## Thumbnails: `OPBreviaryPic` (2038 / 2039)
Recorders can store small preview pictures of recordings (config `Snap.Breviary`: `BreviaryEn`, `BreviaryInteSec`).
```json
{"Name":"OPBreviaryPic","SessionID":"0x…","OPBreviaryPic":{"Channel":0,"NumJpg":1,"Type":"*","StartTime":"2026-11-05 10:00:00","EndTime":"2026-11-05 10:05:00"}}
```
- A successful request is followed by **2039** messages (61440 bytes each, the last shorter) whose payloads, concatenated, form a series of frames in the same container as live view; an **empty 2039 message is the end marker**. A refusal is a single 2039 message with a JSON `Ret`.
- `Ret 109` means "empty search result", not "unsupported". The tested DVR (with `BreviaryEn` true) returns pictures; the tested NVR answers `Ret 109`.
- Phone viewers use this for the strip above the playback timeline. For per-channel thumbnails a viewer can instead decode the first key frame of the **sub stream**: one short session per channel, at most three at a time, cached in memory.

## Parallel sessions
A viewer that opens many streams (grid of four channels, thumbnails) should limit concurrency: each stream is one connection, and recorders have a connection limit. Do not retry a channel that never sends a frame (a channel without a camera is claimed successfully but stays silent); show "no picture" after about 10 s and avoid retrying for a few minutes.
