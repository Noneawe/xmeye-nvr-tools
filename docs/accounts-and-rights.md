# Accounts, groups, rights and passwords (messages 1470 – 1489)

The recorder has users that belong to groups; a group holds a list of **rights** (43 names on the tested NVR, for example `NetConfig`, `GeneralConfig`, `RecordConfig`, `EncodeConfig`, `AlarmConfig`, `VideoConfig`, `Monitor_01`…`Monitor_10`, `Replay_01`…`Replay_10`). The same strings are what the firmware checks on every request, so an account's `AuthorityList` decides what it may do ([configuration.md](configuration.md#rights-needed)). The group `admin` holds all rights; `user` holds a subset (20 of 43 on the NVR, 16 of 41 on the DVR, neither `NetConfig` nor `GeneralConfig`).

## Messages
| Request / reply | Operation | Run live |
|---|---|---|
| 1470 / 1471 | list of all rights | read |
| 1472 / 1473 | users with rights and **password hashes** | read |
| 1474 / 1475 | groups with rights | read |
| 1476 / 1477 | add group | no |
| 1478 / 1479 | modify group | no |
| 1480 / 1481 | delete group | no |
| 1482 / 1483 | **add user** | yes |
| 1484 / 1485 | modify user | no |
| 1486 / 1487 | **delete user** | yes |
| 1488 / 1489 | **change password** | yes (own password) |

All requests carry `"SessionID":"0x…"`. List reads use `{"Name":"","SessionID":…}`. Replies are `{"Name":"","Ret":n,"SessionID":…}`.

## Bodies
| Operation | Body | Status |
|---|---|---|
| Add user | `{"Name":"User","SessionID":s,"User":{"AuthorityList":[rights],"Group":"user","Memo":"","Name":"alice","Password":"<hash>","Reserved":false,"Sharable":true}}` | verified (`Ret 100`, the entry appears with those values) |
| Delete user | `{"Name":"<user>","SessionID":s}` | verified |
| Change password | `{"EncryptType":"MD5","UserName":str,"PassWord":"<old hash>","NewPassWord":"<new hash>","SessionID":s}` | verified for an administrator changing **its own** password (`Ret 100`; the new password logs in, the old one gives login `Ret 203`) |
| Add group | `{"Name":"AddGroup","SessionID":s,"AddGroup":{"Group":{"AuthorityList":[…],"Memo":"","Name":"g"}}}` | from other clients' format; not sent |
| Modify group | `{"Group":{…,"Name":<new>},"GroupName":<old>}` | not sent |
| Modify user | `{"User":{…,"Name":<new>,"Password":""},"UserName":<old>}` | not sent; what an empty `Password` means is unknown |
| Delete group | `{"Name":<group>,"SessionID":s}` | not sent |

## Password forms
- The stored form is an 8-character hash (the "sofia" hash used at login). The user list returns it in `Password`: **anyone who can read the list can log in with it, so treat the list as a secret and never log it.**
- Add user and change password accept an optional top-level `EncryptType`: `MD5_32` = the fields are 32-character MD5 hex strings, which the device converts; `NONE` = plain text, which the device hashes; anything else or no key = already the 8-character form.

## Rules and observed behaviour
- A new account's rights must be a **subset of its group's list**; a right outside it gives `Ret 101` and creates nothing.
- Reading the lists (1470, 1472, 1474) and changing a password (even one's own) require the account-management right: an account in `user` gets **`Ret 107`**, including for its own password. An administrator can change its own password.
- **Deleting right after the account's session closed gives `Ret 104`.** Wait about 15 s and retry; always delete in a `finally` block and compare the user list afterwards.
- Replies on a malformed body are `Ret 117`; other failures map to `101`; no permission is `107`; wrong old password is `106`.
- `Reserved` accounts are built in and should not be renamed or deleted.
- Do not run group, modify-user or password operations against a recorder you do not own; a wrong group change can lock every administrator out.
