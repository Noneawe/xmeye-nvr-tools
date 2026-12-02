# Open questions and operations to avoid

## Not established
- Bit meanings of `Record.Mask` beyond bit 0 (regular recording is verified; motion = bit 1 and alarm = bit 2 are likely, not observed).
- What `SupportPlayBackExactSeek` changes on the wire (the flag is true; no parameter makes `Locate` frame-exact).
- The third stream (`Third`, index 2): neither tested recorder has one. Check `EncodeCapability` before use.
- Why a DVR accepts `ExtRecord` = `ConfigRecord` without producing sub-stream recordings (firmware limit or an extra step).
- Whether any sound is audible through the two-way talk path (protocol accepted on all online channels, speaker presence is not reported).
- How `DSTStart` / `DSTEnd` hours and `Week` are interpreted; the `NetNTP.TimeZone` table.
- Bit meanings of the smart-analytics ability masks (message 2270) and of nibble values above 3 in the day map.
- Behaviour of modify-user (`1484`), group operations (`1476`, `1478`, `1480`), and a password change of **another** user.
- Writes of the advanced network groups (`NetCommon`, `NetDNS`, `NetDHCP`, `NetIPFilter`) were not tested live, deliberately.
- Behaviour on other firmware families, other camera models behind an NVR, and recorders with more than two streams.

## Operations a viewer should not send
- Reboot, shutdown, factory defaults, disk format, log deletion, `OPMachine`, `OPDefaultConfig*`, `OPSetOEMNetCfg` (all in message 1450's family).
- Firmware upgrade ids (`2260` family beyond the identity read).
- Camera link configuration (`NetWork.RemoteDevice*`), which stores camera credentials, and password-recovery / auto-login groups.
- Anything that writes a group you did not read first, or that you cannot restore.
