# Device information, status, events, clock and abilities

All reads below are safe (no state change).

## Identity and hardware
| Request | Reply | Use |
|---|---|---|
| `1020 {"Name":"SystemInfo"}` | `SystemInfo{DeviceType, DigChannel, ChannelNum, …}` | model-level info, channel counts |
| `1020 {"Name":"StorageInfo"}` | per disk `{ModelNumber, PartNumber, Partition[4], PlysicalNo, SerialNumber}` (the key spelling `Plysical` is the device's) | disks; the serial number is sensitive |
| `1048 {"Name":"ChannelTitle"}` | list of channel names | |
| `2088 {"Name":"DeviceInformation"}` | `{ConnectNum, HardDisk:[{IsCurrent, RemainSpace, TotalSpace}], HardDiskNum, RecordState:[bool per channel], Version}` | disk space (**MB**) and which channels are recording. Polled every 30 s by the vendor PC client. The `.[ch]` suffix gives `Ret 103` |
| `1640 {"Name":"OPNetSerach"}` | `{BeginTime, EndTime, StorageCapacity, UseCapacity, bStart}` | recording info; hex strings, capacity in MB |
| `2260` (empty name) | identity block: channel counts, hardware and software version, build time, run time | read only; the rest of the 2260 family uploads firmware and must never be sent |
| `2270` | smart-analytics ability masks (`Algorithm*`, `Intel*`) | bit meanings unknown |
| `1360 SystemFunction` | flag groups: `AlarmFunction`, `CommFunction`, `EncodeFunction`, `OtherFunction`, `PreviewFunction`, … | playback flags `SupportPlaybackLocate`, `SupportPlayBackExactSeek`, `DownLoadPause`, `SupportMaxPlayback`, `SupportSwitchResolution`; `AlarmFunction.HumanDectionNVRNew` |
| `1362 ChannelCameraAbility.[ch]` | `SupportIntellDoubleLight`, `SupManualSwitchDayNight`, `SupportPreventOverExpo`, shutter list, … | per-channel camera abilities; talk / volume flags via `ChannelSystemFunction.[ch]` |
| `NetUse.DigitalAbility.[ch]` (config read) | encode capability masks, `IFrameRange`, `MaxBitrate` | which resolutions/GOP/bitrate are valid |
| `NetWork.ChnStatus` (config read) | per channel `Connected` / `Offline` / `NoConfig`, `CurRes` text such as `4M/800x448/4K` (main name / sub size / max) | which channels have cameras |

`Ret 102` is the answer to ids and ability names the device does not implement; `Ret 103` means the id exists but the body is invalid.

## Online users and log
- **`2280 OPOnlineUsrList`** → `{usrList:[{loginType, usrAddress, usrName}]}`: every logged-in session (names and addresses are sensitive).
- **`1442 OPLogQuery`**: `{"BeginTime":…,"EndTime":…,"LogPosition":0,"Type":"LogAll"}` → up to **128** entries `{Data, Position, Time, Type, User}`; page with `LogPosition = last Position + 1`. Without `Type` the reply is `null`. Filter values defined by the vendor client: `LogAll, LogSystem, LogConfig, LogStorage, LogAlarm, LogRecord, LogAccount, LogFile`; on the tested NVR `LogAll` and `LogAccount` returned entries and the others none (config writes are not logged). Entries contain user names.

## Push events
### Alarms (1500 subscribe, 1504 push)
Send `1500` with an empty `Name` (reply `1501`); then read `1504` messages:
```json
{"AlarmInfo":{"Channel":1,"Event":"VideoMotion","StartTime":"2026-11-05 15:25:07","Status":"Start"},"Name":"AlarmInfo","SessionID":"0x…"}
```
- Events seen: `VideoMotion` and `appEventHumanDetectAlarm`. `Status` is `Start` or `Stop`; on `Stop` the `StartTime` field is the stop moment.
- Use `StartTime` (the recorder's clock), not the arrival time on your host. Each `Start` matched an `[M]` recording on the same channel starting 0–1 s later (allow 2 s of slack).
- The recorder does not appear to resend missed alarms after a reconnect. Use a dedicated connection for pushes.

### Status pushes: `OPTUpData` (1610 subscribe, 1612 cancel)
`{"Name":"OPTUpData","SessionID":s,"OPTUpData":{"UpLoadDataType":N}}` → ack `1611`; afterwards the recorder pushes status changes (record state per channel, digital-channel online state, titles) with ids such as 1616, 1618 and 2054. It is **push on change**, not periodic (further pushes arrived 23, 52 and 86 s later). Cancelling with `1612` stops them. Pushes are per connection.

## Clock, time zone and daylight saving
- **Read:** `1452 {"Name":"OPTimeQuery"}` → `{"OPTimeQuery":"YYYY-MM-DD HH:MM:SS","Ret":100}`, the device's local clock. File names, file lists, alarm times and playback timestamps all use this clock. On a tested NVR it was 383 s behind the host, so **always use the recorder's times for anything that refers to recordings**.
- **Set:** `1450 {"Name":"OPTimeSetting","SessionID":s,"OPTimeSetting":"YYYY-MM-DD HH:MM:SS"}` (the phone's local time) → `Ret 100`. A +383 s set worked. **Effect on recordings:** the running files closed at the old time and new ones started at the new time, so a forward jump leaves a hole in the timeline (and a backward jump would overlap). Id 1450 belongs to the destructive family (default config, log delete); send only the `OPTimeSetting` form. If NTP is on (`NetWork.NetNTP.Enable`), a manual set may be overwritten.
- **Time zone** `System.TimeZone` = `{"FirstUserTimeZone":0,"timeMin":N}` with `timeMin` = −(UTC offset in hours without DST) × 60: UTC+1 → `-60`, so positive means west of UTC.
- **DST** is in `General.Location`: `DSTRule` `"On"`/`"Off"` and `DSTStart`/`DSTEnd` = `{Year, Month, Day, Hour, Minute, Week}` (`Week` 0 on every observed recorder). The vendor phone app fills the start/end as the first midnight that is (not) in DST for the current year, so the year in these fields needs refreshing each season. `General.DstTimeOffset.OffsetTime` (60) looks like the DST shift in minutes. `NetWork.NetNTP.TimeZone` is an index into the PC client's zone list (14 = UTC+01:00 Berlin/Amsterdam/Paris/Rome, 13 = UTC+00:00 London; the order of entries above 17 is likely, not verified).
- How the device applies `DSTStart`/`DSTEnd` could not be observed (needs a changeover).

## Camera modes (read)
Per-channel names need `.[ch]`: `Camera.Param`, `Camera.ParamEx` (`DayNightSwitch`, `LowLuxMode`, `Ldc`, `Dis`, …), `Camera.WhiteLight` (`WorkMode`, `Brightness`, `WorkPeriod`, `MoveTrigLight`), `Detect.HumanDetection` (`Enable`, `ObjectType`, `PedRule[]`), `NetUse.DigitalHumanAbility`, `NetUse.DigitalLightAbility.[ch]` (`SupportCameraWhiteLight`, `SupportDoubleLightBulb`, `SupportMusicLightBulb`). Two camera classes appeared on the NVR: "smart" cameras (white light, human detection, low-lux mode, advanced day/night values) and basic cameras exposing only the first three day/night modes. Writing these: [configuration.md](configuration.md).
