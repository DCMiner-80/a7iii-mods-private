# Sony A7 III MODS

Community-developed, experimental RAM-only modifications for the **Sony A7 III (ILCE-7M3), firmware 4.04 only**. The pack uses Mod Loader v2 (MLV2) to add a **MODS** tab (MENU → tab 7) without intentionally flashing the camera firmware.

## Project status — actively in development

The current pack is usable and has been tested on my own A7 III, including actual wedding coverage. I have used the high-bitrate 4:2:2 modes for real-world shooting and the 6K-oversampled 1080p 24p mode for interviews. Results have been encouraging, but this is still an experimental project. I am actively fixing bugs, improving compatibility and testing reliability. Not every mode, camera condition or combination of mods has been validated.

During one continuous 1080p 60p high-bitrate take of nearly 30 minutes, the camera displayed an overheating warning but continued recording. The cause has not been isolated. Higher bitrates also consume storage much faster. Please test on your own equipment before relying on the mods for important footage or paid work.

## ⚠️ Disclaimer — use at your own risk

**This is unofficial, experimental software. It is not affiliated with, endorsed by, or supported by Sony.**

The software is provided **AS IS**, without warranty of any kind, express or implied, to the fullest extent permitted by applicable law. Camera modifications can cause freezes, unexpected behavior, recording failure, overheating, corrupted or lost footage, persistent settings changes, warranty or service issues, or damage to equipment. RAM-only operation is intended to be reversible, but does not guarantee safety or recovery.

By choosing to install or use these modifications, you accept the risks and responsibility for your own equipment and data. To the fullest extent permitted by applicable law, the maintainer and contributors are not liable for damage, malfunctions, bricked cameras, data loss, lost income, interrupted shoots or other losses arising from installation, use, misuse or inability to use this software. Nothing in this notice limits rights or liabilities that cannot lawfully be excluded.

**Use only on the specified camera and firmware. Do not use on other models or firmware versions.** Keep backups, use a charged battery, follow the instructions and verify stock operation after testing. Stop if the camera behaves unexpectedly; do not repeatedly retry a failed installation. Do not attempt battery removal or USB disconnection during an active transfer or recording.

## Current pack

`MLV2.TAR` SHA-256 `128439d9…` + `libJit.so` SHA-256 `9275ed72…`. The launcher checks both full hashes against the pinned pack. See [manifest.json](manifest.json) and [HANDOFFS.md](HANDOFFS.md).

| Mod | What it does | Status |
|---|---|---|
| **Recipe Lab** | 77 colour recipes via Creative Style / WB / DRO. ON → left/right = recipe, up/down = brand group, ENTER locks | Camera-tested |
| **Film Sims 3D** | 56 hardware 3D-LUT looks, baked into video and JPEG | Camera-tested |
| **Pro 422 Bitrate** | Six NTSC XAVC S modes: 4:2:2 H.264 with 10-bit coding, 4K 24/30p up to 200 Mb/s, HD 24/30/60p up to 194 Mb/s, HD 120p up to 200 Mb/s; includes APS-C HD 59.94p oversampling | Camera-tested; known limitations below |
| **6K 24p/30p** | Oversampled 1080p recording at 24/30p | Camera-tested; follow activation restrictions |
| **Arri Curves** | S-Log3 ARRI-style gamma curve (bionz-x-research) | Included as-is; not retested in current pack |
| **Full Touch Menu** | Touch navigation in Sony menus | Partial; not inside MODS |
| **Remove NTSC/PAL Banner** | Suppresses the NTSC/PAL warning after an OFF/ON cycle | Camera-tested |
| **Mods Tab Look** | MODS tab icon (always on) | Working |

**Important:** Pro 422's 10-bit coded output does not mean true 10-bit sensor/ISP output. The underlying image pipeline remains 8-bit. The improvements are higher bitrate, chroma sampling and encoder coding precision. See [Pro 422 technical notes](docs/PRO_422_BITRATE.md); some implementation details there describe earlier builds.

### ⚠️ 6K 24p/30p — mandatory activation steps

> [!WARNING]
> **DO NOT select or record in XAVC S 4K while the 6K 24p/30p mod is enabled.** This mod is intended for oversampled Full HD (1080p), not 4K recording.

1. Stop recording. Set File Format to **XAVC S HD** and select **24p 50M** or **30p 50M** (NTSC).
2. Make sure **Pro 422 Bitrate is OFF**. Do not enable both mods together.
3. Open MENU → MODS → **6K 24p/30p** and toggle it ON.
4. Turn the camera's physical power switch **OFF**, wait at least **5 seconds**, then switch it **ON** again. Keep the battery inserted. This power cycle is required to load the mod correctly.
5. Record a short test clip and verify the image before shooting important footage.

**Repeat the OFF → wait 5 seconds → ON power cycle every time you enable this mod.** Skipping it can cause scrambled footage. When disabling the mod, perform the same power cycle before returning to 4K or switching to another recording configuration. Do not remove the battery for this activation step; a battery removal clears the RAM-only mod pack.

### Known issues and operating precautions

- Use NTSC modes for Pro 422; PAL and unlisted recording modes are not covered. Actual bitrate varies with scene and mode. Camera playback may glitch with 4:2:2 files; verify clips on a computer in a compatible decoder.
- Turn the camera power switch OFF for 5 seconds then ON after enabling Pro 422 (current v7h build) or after **every** activation of 6K 24p/30p, as described in [HANDOFFS.md](HANDOFFS.md). Do not confuse this with a full battery reset.
- **Do not use 4K while 6K 24p/30p is enabled.** Pro 422 and 6K 24p/30p are mutually exclusive. Never force simultaneous activation.
- Use only one colour mod at a time (Recipe Lab, Film Sims 3D, Arri Curves). Disable the previous mod before enabling another. Avoid Sony Picture Effect while Film Sims 3D is active (known crash risk).
- Full Touch Menu does not currently work inside the MODS tab. NTSC/PAL warning can still appear after a cold boot.
- One Pro 422 recording previously reverted to stock encoding unexpectedly. Check the first clip before relying on the mode. Long-take stability, thermal behavior, card stalls and audio sync are still under investigation.
- Use fast compatible SD cards and monitor temperature and remaining capacity. Stop recording and allow cooling if the camera displays a temperature warning.
- The full three-stage Arrivederci port is experimental research, not included in the current pack.

## Install on a computer (macOS)

```bash
git clone https://github.com/abetllacer/a7iii-mods-private.git
cd a7iii-mods-private
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run_a7m3_ram_test.py --check
```

`--check` is read-only: it verifies pack hashes and that the camera is visible on USB.

## Run on the camera

1. Confirm ILCE-7M3 firmware 4.04. Fully cold-reset the camera before installing (power off, battery out 10–15 seconds, then reinsert). Use a charged battery and back up cards. **Bluetooth Function = Off**, **USB Connection = Mass Storage** (MTP is refused). Connect USB.
2. Unmount camera disks if mounted (only volumes named *Sony DSC Media*): `diskutil list`, then `diskutil unmountDisk /dev/diskN` using the correct camera disk identifier.
3. Run `sudo .venv/bin/python run_a7m3_ram_test.py --run`. Follow the launcher prompts and never interrupt an active transfer.
4. After the operation finishes, unplug USB, MENU → tab 7 **MODS**. Enable only the intended mod and follow any required switch cycle.
5. Optional, before power-off: plug back in (Mass Storage), unmount, `sudo .venv/bin/python run_a7m3_ram_test.py --fetch-logs` (read-only; copies mod logs to `camera_logs/`).
6. To return to stock: stop recording and finish all transfers, turn off the mods and camera, remove battery for 10–15 seconds, then reinsert and verify stock menu and recording. A normal power-switch cycle alone may retain RAM patches. If stock operation does not return, stop and seek appropriate service/support.

Windows: the launcher can use Python and a compatible libusb (WinUSB) driver, run as Administrator; driver setup and operation are platform-dependent.

### Android installer (experimental)

The separate [android-mod-installer branch](https://github.com/abetllacer/a7iii-mods-private/tree/android-mod-installer/android) contains the Android USB-OTG installer. v0.7.0 has passed an actual installation and receipt verification on my camera. Follow the branch-specific preparation instructions (including empty SD slots and unmounted storage); Android USB permission prompts and disconnect/reconnect may still be necessary. Do not assume compatibility with every phone, cable or Android version. The current APK is a debug/release-candidate build, not a fully supported public release.

## Reporting bugs

Please report reproducible issues with camera model and firmware, mod pack version/hash, enabled mods, recording format/frame rate, steps to reproduce, expected vs actual behavior, and relevant logs. Remove serial numbers, personal information and private footage before posting. If the camera is unresponsive, do not automatically reinstall.

## Adding or changing a mod

- Mod sources: `src/<mod>/` (`build_<mod>.py`, Unicorn tests `test_*_unicorn.py`). Built mods go into `components/`.
- `python3 build_custom_pack.py` rebuilds `MLV2.TAR`, `libJit.so`, `manifest.json` and launcher pins.
- Some build scripts still point at reference repos on the original development Mac (ZVE10-Plugin, bionz-x-research, firmware). Installing and running needs none of these; rebuilding some mods requires local dependencies and legally obtained firmware.
- Record changes, new pack hashes and test results in `HANDOFF.md`. Never commit camera firmware, personal logs, footage, credentials or proprietary LUT data.

## Layout

| Path | What |
|---|---|
| `MLV2.TAR`, `libJit.so`, `manifest.json` | Built pack |
| `run_a7m3_ram_test.py` | Desktop launcher |
| `components/` | Built mods and loader |
| `src/` | Mod and guard sources |
| `pmca/` | sony-pmca-re USB transport |
| `share/` | Community pack and upstream licences |
| `HANDOFFS.md` | Current status, open issues, roadmap |
| `HANDOFF.md`, `HANDOFF_MENU_TOUCH.md` | Historical test records |

## Credits and licensing

This project would not exist without the original developers and the Sony camera reverse-engineering community. A7 III MODS builds on their work; it does not claim authorship of the upstream projects.

### Mod credits

| Mod / component | Original work and contributions |
|---|---|
| **Recipe Lab** | **André Domingues ([voxivoid](https://github.com/voxivoid))** — [recipe-lab-sony-pmca](https://github.com/voxivoid/recipe-lab-sony-pmca), original recipe application and all 77 recipes. A7 III port, live-view interface and integration by this project. |
| **Film Sims 3D** | **[nolan2628](https://github.com/nolan2628)** — [ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin), original colour-pipeline hook and 56 ZPLOOK01 looks. A7 III port, compatibility fixes and integration by this project. |
| **Arri Curves (Arrivederci)** | **[ivica00](https://github.com/ivica00)** and [bionz-x-research](https://github.com/ivica00/bionz-x-research) contributors — original ARRI-style gamma mod and A7 III port. Included here under the Arri Curves name. |
| **Full Touch Menu** | **ivica00 / bionz-x-research** — original Menu Touch Full implementation and A7 III port. Adapted and tested for this pack. |
| **Mods Tab Look** | **ivica00 / bionz-x-research** — original MODS tab appearance. |
| **Pro 422 Bitrate** | **[A7 III MODS project](https://github.com/abetllacer)** — custom encoder-table modifications, bitrate increases and HD oversampling integration, building on community BIONZ X research. |
| **6K 24p/30p** | **A7 III MODS project** — custom oversampled HD recording research and MODS toggle, building on community sensor and imaging-pipeline research. |
| **Remove NTSC/PAL Banner** | **A7 III MODS project** — custom RAM-only warning suppression. |
| **Mod Loader v2 (MLV2), MODS tab and RAM launcher** | **ivica00 / bionz-x-research** — original loader, menu integration, USB-to-RAM launcher and foundational A7 III FW 4.04 research. |
| **Sony USB transport** | **[ma1co](https://github.com/ma1co)** and [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) contributors — USB communication library and protocol research. |
| **Pack integration, Android installer and field testing** | **[Abet Llacer (abetllacer)](https://github.com/abetllacer)** — project maintainer, A7 III adaptations, packaging, bug fixes and real-world camera testing. |

Special thanks to all community researchers, testers and contributors who have shared findings, source code, feedback and camera test results. Please support and star the original projects as well.

### Licensing

Recipe Lab and Film Sims 3D are derived from GPL-3.0 projects and retain their GPL-3.0 licensing. MIT-licensed upstream components retain their MIT licences. See the [bundled licence texts](share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/LICENSES/) and upstream notices. Individual components retain their respective licences; this README does not relicense third-party code or assets. Contributions and redistribution must respect applicable licensing and rights.
