# Wire format, sessions and return codes

## Header (20 bytes, little endian)
`<BB2xIIBBHI` = head `0xFF`, version, 2 reserved bytes, session id (u32), sequence (u32), byte 12, byte 13, message id (u16), body length (u32).
The body is JSON terminated by `\x0a\x00` (media messages carry binary instead).

| Field | Notes |
|---|---|
| Message id | A reply is usually request id + 1. Exceptions are listed in [the id table](#message-ids-used-by-a-client). |
| Byte 12 | **Channel index (0-based)** for by-time playback (`1424` claim and every `1420` control message). In multi-packet replies it is the total packet count. |
| Byte 13 | Current packet number in multi-packet replies. |
| Session id | Taken from the login reply (a hex string such as `0x00000012`); put the same value in the JSON `SessionID` of every request. |

## Sessions
- One TCP connection = one login. A connection can carry **one** playback or monitor claim: a second `Claim` answers `Ret 103`, even after `Stop`. Seeking to another file, switching channel or switching main/sub means a new connection and a new login.
- Several playback sessions in parallel work (seven channels at once were tested). Recorders have a connection limit; a refused claim is the first sign (`Ret 103`, and `Ret 122` is likely the connection limit).
- `KeepAlive` is `1006 {"Name":"KeepAlive","SessionID":…}` (reply `1007`). A paused playback session survived 900 s without keep-alives; longer is untested. The login reply carries `AliveInterval`.
- Closing the socket ends the session. A client that blocks on `recv` can use a watchdog that closes the socket after a timeout.
- Login type `DVRIP-Web` is accepted. A wrong password gives `Ret 203` on the tested firmware (`Ret 106` appears in other clients' tables).
- Pushes (alarms, status) arrive on the same socket, so a client that mixes requests and pushes should use a dedicated connection for each.

## Return codes
| `Ret` | Meaning as observed |
|---|---|
| 100 | OK |
| 101 | Bad field or value (for example a right outside the chosen group when adding a user) |
| 102 | Not implemented / feature not supported (answer to unknown message ids and unknown ability names) |
| 103 | Implemented, but the body or state is invalid (second claim on a session, rejected channel) |
| 104 | User still logged in (deleting an account right after its session closed) |
| 106 | Wrong password in the account-change path |
| 107 | No permission (needs a right the account lacks; applies to reads too) |
| 108 | Blocked (`OPSNAP` snapshot on the tested firmware) / connect failure in the mail and FTP test commands |
| 109 | Empty search result (`OPBreviaryPic` thumbnails) |
| 117 | Empty or malformed body |
| 119 | No file found |
| 122 | Likely: connection limit reached |
| 150, 602, 603 | Stored, takes effect after a restart (config writes) |
| 203 | Wrong login password |
| 607 | Unknown config group or missing channel suffix |

A `Ret 100` on a **config write does not prove the value was stored**: see [configuration.md](configuration.md).

## Message ids used by a client
| Id (request / reply) | Name | Notes |
|---|---|---|
| 1000 / 1001 | Login | |
| 1006 / 1007 | KeepAlive | |
| 1020 / 1021 | SystemInfo, StorageInfo | device and disk hardware info |
| 1042 / 1043, 1040 / 1041 | Config get / set | see [configuration.md](configuration.md) |
| 1048 / 1049 | ChannelTitle | channel names (1046 on some firmwares) |
| 1360 / 1361 | SystemFunction | capability flags |
| 1362 / 1363 | Ability read, `ChannelCameraAbility.[ch]` and similar | the same name through 1042 gives `Ret 607` |
| 1410 / 1411 live data 1412 | OPMonitor Start, data | live |
| 1413 / 1414 | OPMonitor Claim | live |
| 1420 | OPPlayBack control | no JSON reply |
| 1422 | Playback data | 32768-byte chunks, empty = end |
| 1424 / 1425 | OPPlayBack Claim | |
| 1426 | Download data | |
| 1430, 1432, 1433, 1434 | Two-way talk | see [live-and-media.md](live-and-media.md) |
| 1440 / 1441 | OPFileQuery: file list | |
| 1442 / 1443 | OPLogQuery | device log |
| 1444 / 1445 | Day record map (binary) | |
| 1446 / 1447 | Calendar | |
| 1450 / 1451 | System manager: clock set, default config, log delete | **destructive family** |
| 1452 / 1453 | OPTimeQuery | |
| 1470 – 1489 | Accounts, groups, rights, password | see [accounts-and-rights.md](accounts-and-rights.md) |
| 1490 / 1491 | Day record map, JSON form | |
| 1500 / 1501, 1504 | Alarm subscribe, AlarmInfo push | |
| 1560 / 1561 | OPSNAP snapshot | unreliable |
| 1610 / 1611, 1612 / 1613 | Status-push subscribe / cancel (OPTUpData) | |
| 1636 / 1637, 2008 / 2009 | Mail test, FTP test | send a real message / connect to the target |
| 1640 / 1641 | Recording info | `OPNetSerach` |
| 1774 / 1775 | DDNS apply | |
| 2038 / 2039 | OPBreviaryPic thumbnails | picture data arrives in 2039 messages |
| 2088 / 2089 | DeviceInformation | disks and per-channel record state |
| 2270 / 2271 | Smart-analytics ability masks | read only |
| 2280 / 2281 | Online users | |

Ids that belong to destructive or upgrade families (`1450`, firmware upgrade ids `2260`-`2267` except the info read, default-config and format operations) should never be sent by a viewer.
