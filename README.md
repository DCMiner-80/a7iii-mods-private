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

## Installation guide — Windows, macOS and Android

Choose either the desktop launcher (Windows/macOS) or the Android USB-OTG installer. They load the mods into camera RAM; no permanent firmware update is required.

### 1. Prepare the camera (all platforms)

- Confirm **Sony A7 III (ILCE-7M3), firmware 4.04** in MENU → Setup → Version. USB device detection alone does not verify model or firmware.
- Charge the battery, back up footage and remove both SD cards (recommended for desktop; required by the Android workflow). Close any camera-control software.
- With no recording or transfer running, power OFF, remove the battery for 10–15 seconds, reinsert it and turn the camera ON. Do this before each fresh installation.
- Set **Network → Bluetooth Function → Off** and **Setup → USB Connection → Mass Storage**. If Bluetooth was on, power-cycle after disabling it.
- Use a reliable USB data cable, not a charge-only cable. Connect directly to the computer or phone.

### 2. macOS installation

**Requirements:** Python 3, Terminal, the repository files and a USB data cable. Install Python from [python.org](https://www.python.org/downloads/) if needed. Git is optional if downloading the ZIP.

1. On GitHub, choose **Code → Download ZIP**, extract it and open Terminal in the extracted folder (the folder containing `run_a7m3_ram_test.py`). Alternatively clone it with Git:

   ```bash
   git clone https://github.com/abetllacer/a7iii-mods-private.git
   cd a7iii-mods-private
   ```

2. Create a Python virtual environment and install the pinned dependencies:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

3. Connect the prepared camera. If a Sony DSC Media disk is mounted, identify it with:

   ```bash
   diskutil list external
   ```

   Unmount only the verified camera disk, replacing `/dev/diskN` with its actual identifier (never select your Mac's disk):

   ```bash
   diskutil unmountDisk /dev/diskN
   ```

4. Run the read-only preflight:

   ```bash
   .venv/bin/python run_a7m3_ram_test.py --check
   ```

   Continue only if the pack hashes are valid and the output says `PREFLIGHT READY: detected 054C:0C02`. A preflight NOTE is not a pass, even if the command exits successfully.

5. Load the mods:

   ```bash
   sudo .venv/bin/python run_a7m3_ram_test.py --run
   ```

   Enter your Mac administrator password if requested and type `YES` at the launcher's confirmation. Do not unplug or switch off the camera during transfer. Continue to step 4 below after the launcher finishes successfully.

### 3. Windows installation (PC)

**Requirements:** Python 3, PowerShell, [Zadig](https://zadig.akeo.ie/) for the WinUSB driver when needed, and a USB data cable. Windows driver setup is based on the existing community pack instructions; this expanded guide has not been independently tested on a Windows PC.

1. Download and install Python from [python.org](https://www.python.org/downloads/windows/). Enable **Add Python to PATH** if offered.
2. Download **Code → Download ZIP** from GitHub and extract it. Open PowerShell **as Administrator** and change to the extracted folder containing `run_a7m3_ram_test.py`. Alternatively, with Git installed:

   ```powershell
   git clone https://github.com/abetllacer/a7iii-mods-private.git
   cd a7iii-mods-private
   ```

3. Create a virtual environment and install the repository dependencies (no PowerShell activation or execution-policy changes are necessary):

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. Connect the prepared camera in Mass Storage mode. Close Explorer windows accessing camera media. If the compatible WinUSB driver is not already available, open Zadig as administrator, choose Options → List All Devices, and identify the **Sony camera by USB ID 054C:0C02**. Select WinUSB and install/replace the driver only for that exact camera interface. The camera's service-mode USB ID is **054C:0336** and also requires a compatible WinUSB driver when it appears. Follow the upstream driver setup guidance linked in the [community pack README](share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/README.md). Never select another USB device. Replacing the stock Mass Storage driver may affect normal camera file browsing; restore the original driver via Windows Device Manager when needed.
5. Run the read-only preflight:

   ```powershell
   .\.venv\Scripts\python.exe run_a7m3_ram_test.py --check
   ```

   Continue only if the pack hashes are valid and `PREFLIGHT READY: detected 054C:0C02` appears. If USB detection or driver setup fails, stop and resolve it first.
6. Load the mods:

   ```powershell
   .\.venv\Scripts\python.exe run_a7m3_ram_test.py --run
   ```

   Type `YES` at the confirmation. Keep the camera connected until the operation finishes. If the service-mode driver is missing and installation fails, do not blindly retry; resolve the driver issue and perform a fresh cold reset before any new installation.

### 4. After desktop installation (Windows/macOS)

1. After successful transfer and service-mode exit, disconnect USB and wait for normal shooting mode. Open MENU → tab 7 **MODS**.
2. Enable the desired mod. Follow the mandatory [6K activation steps](#️-6k-24p30p--mandatory-activation-steps) and power-switch requirements above.
3. Record and inspect a short test clip before important footage. A successful USB transfer alone does not establish every mod works.
4. Optional: before powering off, reconnect in Mass Storage mode and unmount camera volumes on macOS as above. Retrieve the receipt and logs using the platform command below:

   macOS:
   ```bash
   sudo .venv/bin/python run_a7m3_ram_test.py --fetch-logs
   ```

   Windows (administrator PowerShell):
   ```powershell
   .\.venv\Scripts\python.exe run_a7m3_ram_test.py --fetch-logs
   ```

   Logs are saved under `camera_logs/`. This is a read-only receipt/log retrieval, not another installation.

### 5. Android installation (USB OTG, experimental)

**[Download Android APK (Google Drive)](https://drive.google.com/file/d/1ixkIsl_-7M-9J4Jrmai3Ga4IBCM6VR0E/view?usp=drivesdk)**

1. Use a compatible Android phone (Android 9 or later) with USB host/OTG support. Download the APK from the maintainer's link and allow installation from that source if prompted. It is an experimental release candidate, not a Play Store release.
2. Prepare the camera using step 1: FW 4.04, charged battery, cold reset, **both SD slots empty**, Bluetooth OFF, Mass Storage USB, and no mounted camera storage.
3. Connect the camera to the phone via a compatible USB OTG data cable/adapter. Open A7 III MODS and allow Android's USB access prompt.
4. Tap **Apply Mods** once. Keep the cable connected until transfer ends. Do not start a second installation while a receipt is pending.
5. When prompted or once transfer is complete, disconnect USB, leave the battery inserted, and verify MENU → MODS is visible and the camera responsive.
6. Reconnect the same camera within five minutes while the app session is still open. The v0.7.0 flow attempts one automatic read-only receipt verification; grant USB permission if asked. A success toast indicates verified completion. If verification remains pending or fails, do not automatically reinstall.
7. After completion and disconnection, reinsert the SD cards when the camera is off, then test recording. Follow the mod-specific power-cycle instructions.

The [Android source and detailed notes](https://github.com/abetllacer/a7iii-mods-private/tree/android-mod-installer/android) are on a separate branch. v0.7.0 installation and receipt verification have been observed on the maintainer's camera, but compatibility with all phones and cables is not guaranteed. The linked APK is supplied by the maintainer; its file hash and contents have not been independently verified for this README.

### 6. Returning to stock / troubleshooting

- To clear the RAM pack, finish all recording and transfers, turn off the mods and camera, remove the battery for 10–15 seconds, reinsert and verify normal stock operation. A regular OFF/ON power-switch cycle with the battery inserted may retain mods.
- If installation fails, save the error/log if available. Do not disconnect during an active transfer or repeatedly retry an ambiguous activation. If the operation has ended and the camera is responsive, perform a cold reset before attempting another install.
- If dependencies fail to install, report your OS, Python version and exact error. Do not skip the dependency or hash checks.
- If stock operation does not return after a cold reset, stop and seek appropriate service/support.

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
