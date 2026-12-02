# Configuration: reading, writing and what is actually stored

## Transport
| Operation | Message | Body | Reply |
|---|---|---|---|
| Read a group | 1042 → 1043 | `{"Name":"<group>","SessionID":"0x…"}` | `{"Name":"<group>","<group>":<object>,"Ret":100}` |
| Write a group | 1040 → 1041 | `{"Name":"<group>","SessionID":"0x…","<group>":<whole object>}` | `Ret 100` |

- Per-channel groups need the suffix `.[channel]` (0-based), for example `Camera.Param.[2]`. The bare name gives `Ret 607`, as does an unknown group. Some per-channel lists (`NetUse.DigitalEncode.[ch]`) come back as a list of one object.
- **A write replaces the whole object.** Read the group, change one field, send the complete object back. There is no "apply" message: a successful write is the apply.
- **`Ret 100` does not prove the value was stored.** Wait (about 1.5 s; 3.5–4 s for encoder changes), read the group again and compare. Some groups are accepted and silently dropped (see below). Report success only when the read-back shows the new value, and treat "accepted but unchanged" as "not supported on this channel", not as a transport error.
- `Ret 150`, `602`, `603` mean "stored, takes effect after the recorder restarts" (a write to a network port group answered 603 and the value did change).
- After some writes the recorder adds default keys that the earlier read lacked (for example `EventHandler.AlarmLedMode: null`, zero-filled rule points). Writing the old object back does not remove them. When checking a restore, compare only the keys of your backup.
- Keep a backup of the object before every write and offer an undo (write the backup back, read again).

## Rights needed
Each group is protected by a named right. A group without the right answers **`Ret 107` to reads as well as writes**, and the reply carries no hint which right is missing.

| Right | Groups |
|---|---|
| `NetConfig` | `NetWork.*` (NetCommon, NetIPFilter, NetDHCP, NetDDNS, NetEmail, NetNTP, NetDNS, NetFTP, NetARSP, Upnp, Wifi, AlarmServer, Nat, RTSP …) |
| `GeneralConfig` | `General.*` |
| `RecordConfig` | `Record` (`ExtRecord` very likely) |
| `EncodeConfig` | `AVEnc.Encode` (other encode groups likely) |
| `AlarmConfig` | `Alarm.*`, `Detect.*` |

An account that holds only `NetConfig` (plus any one monitor right) can redirect alarm pushes, mail and uploaded files to another host, so `NetConfig` is not a harmless "network view" right. Reading `NetEmail` and `NetFTP` returns their stored credentials.

## Per-channel groups: which ones keep a write
Tested on one IP-camera channel of an NVR (229 single-field changes, each read back and restored): 110 persisted, 119 were accepted and ignored, none rejected, no other field changed.

| Group (`.[ch]`) | Fields that persist | Ignored on the tested camera |
|---|---|---|
| `NetUse.DigitalEncode` | main and sub: `Resolution`, `FPS`, `BitRate`, `BitRateControl`, `GOP`, `Quality`, `Compression`, `ExtraFormat.AudioEnable` | `MainFormat.AudioEnable` (true → false) |
| `AVEnc.VideoWidget` | all, including `ChannelTitle.Name` (the new name appears in `ChannelTitle`, message 1048) | |
| `AVEnc.EncodeStaticParam` | `Level`, `Profile` | |
| `AVEnc.VideoColor` | `Acutance` | brightness, contrast, hue, saturation, gain, white balance, `Enable` |
| `Camera.Param` | `DayNightColor`, `PictureFlip`, `PictureMirror` | the other 17 (exposure, gain, shutter, BLC, IR-cut, noise filter, white balance …) |
| `Camera.ParamEx`, `Camera.ClearFog` | | all |
| `Detect.MotionDetect` | all 33 fields (NVR-side detection), including every `EventHandler` field | |
| `Detect.MotionDetectIPC`, `BlindDetect`, `LossDetect` | | camera-side detection |
| `Detect.FaceDetection`, `Detect.Analyze`, `Detect.AnalyzeLink` | yes | |
| `Analyze.Avd/Cpc/Osc/Pea/Pub` | | all (smart analysis settings, on that channel) |
| `Record`, `ExtRecord` | `PreRecord`, `PacketLength`, `Redundancy`, `Mask`, `RecordMode` (`ExtRecord` is written as the whole list, one entry changed) | |
| `Snap.SnapConfig`, `NetWork.Pos`, `Media.DecodeParam`, `Alarm.NetAlarm` | yes | `Alarm.IPCAlarm` |

Reading: groups the NVR keeps itself (encode settings it pushes to the camera, record schedule, motion detection, overlays, snapshots) persist; settings that live inside the camera and are not exposed by that camera's protocol are accepted and dropped. Do not offer fields the device ignores. Whether the ignored image fields persist on other camera models is unknown.

### Encode settings (verified on the live stream)
- **Resolution names** accepted and applied: main `1080P` → 1920×1080, `720P` → 1280×720, `3M` → 2304×1296, `4M` → 2560×1440; sub `CIF` → 352×288, `VGA` → 640×480, `D1` → 704×576. The allowed names come from `NetUse.DigitalAbility.[ch]`: a compression mask, `ImageSizePerChannel` (main) and `ExImageSizePerChannelEx` (sub) as bit masks, `IFrameRange` (GOP range, for example 1..12) and `MaxBitrate` (kb/s).
- `Compression` `H.264` / `H.265` changes the codec of main and sub. `FPS` is exact (15 → 10 gave 9.9 fps). `GOP` is in **seconds** (4 → 2 halved the key-frame spacing). `BitRateControl` `CBR` raised a nearly static scene's rate from about 270 to about 2490 kb/s; `BitRate` alone under VBR had no measurable effect on a static scene.
- Each change took effect within about 4 s and interrupts that channel's stream briefly: change one thing at a time. Recording continued.
- `Camera.Param.PictureFlip` / `PictureMirror` = `"0x00000001"` flips the live picture vertically / mirrors it horizontally (verified by comparing frames).
- `Camera.Param.DayNightColor` is an enum written as a hex string `"0x0000000N"`: 0 starlight infrared, 1 full colour, 2 black and white, 3 smart alarm, 4 full-colour vision, 5 general night vision. Values 4 and 5 are offered only on cameras whose `ChannelCameraAbility` has `SupportIntellDoubleLight` = 1. The stored value changed on a write; the effect on the picture was not checked.

### Sub-stream recording
`ExtRecord` has the same shape as `Record` (list per channel of `{Mask, PacketLength, PreRecord, RecordMode, Redundancy, TimeSection}`). `RecordMode`: `ClosedRecord` (off) or `ConfigRecord` (on by schedule). Details and the DVR caveat: [playback.md](playback.md).

## Network groups (shapes; types only)
Every `Server` object is `{Address:str, Anonymity:bool, Name:str, Password:str, Port:int, UserName:str}` (`Anonymity` true = no credentials). Addresses of NTP and similar servers can be hex IPv4 strings (little-endian: `0x0100060A` = 10.6.0.1).

| Group | Shape |
|---|---|
| `NetWork.NetDDNS` | list of 5: `{DDNSKey, Enable, HostName, Server}` (+ `Online:bool` on some firmwares) |
| `NetWork.AlarmServer` | list of 5: `{Alarm, Enable, Log, Protocol, Server}` (alarm push targets; default port 15002) |
| `NetWork.NetEmail` | `{Enable, MailServer, Port, Recievers:[5], Schedule:[2], SendAddr, Title, UseSSL:int}` (the key is spelled `Recievers`) |
| `NetWork.NetFTP` | `{Directory, Enable, MaxFileLen, Server}` |
| `NetWork.NetNTP` | `{Enable, Server, TimeZone:int (index into the client's zone list), UpdatePeriod}` (the name `NetWork.NTP` gives 607) |
| `NetWork.Nat` | `{Addr, DnsServer1, DnsServer2, NatEnable, Port, XMeyeMTU}` (cloud traversal) |
| `NetWork.Upnp` | `{Enable, HTTPPort, MediaPort, MobilePort, State}` (`State` is read-only) |
| `NetWork.NetARSP` | list of 5: `{ARSPKey, Enable, HttpPort, Interval, Server, URL}` |
| `NetWork.NetDHCP` | list per interface: `{Enable, Interface}` |

Helpers next to the groups: `1636 OPMailTest` (needs `UserCode`/`DeviceCode`; `Ret` 100 ok, 101 failure, 106 login refused, 108 connect/time-out, 109 mail-only failure), `2008 OPFTPTest`, `1774 OPDDNSAPPLY` (the reply `Ret` carries the client's connect state, not an error). The tests send a real message or connect to the target.

### Rules for a client that writes network groups
1. Send only the group you mean to change, then read back and compare. The official PC client rewrote groups the user did not touch on Apply (and moved `NetNTP.TimeZone` by one), so do not copy that behaviour.
2. Never write `NetCommon`, `NetCommonEx`, `NetDHCP`, `NetDNS` or `Wifi` remotely without a way back: a wrong address, gateway or port ends the session and can make the device unreachable. Offer these only behind an explicit "advanced" confirmation.
3. `AlarmServer`, `NetDDNS`, `NetEmail` and `NetFTP` make the recorder connect to a host you chose. Do not store their passwords in logs.
4. Hide groups that hold other systems' passwords (camera links `RemoteDevice*`, password-recovery answers, auto-login).

## Time zone and daylight saving
See [device-status.md](device-status.md#clock-time-zone-and-daylight-saving).
