# Sony A7 III MODS

Experimental, RAM-only Mod Loader v2 (`MLV2`) pack for the **Sony A7 III (`ILCE-7M3`), Firmware 4.04 only**. Adds a **MODS** tab (`MENU → tab 7`) without flashing camera firmware.

> [!TIP]
> **Now Stable (2026-12-18):** The intermittent camera restarts and `ERR 25` issues on **Film Sims 3D**, **Recipe Lab**, and **Cinema HUD** are **fixed and camera-verified**. All three now share a reload-safe GPU `postRender` hub (`PRH1`) with **zero background threads** across all 10 mods and zero-blink overlays in both Photo and Movie modes.
>
> **Important when updating from an older build:** Perform the **Full Cold Reset (capacitor drain)** in Step 1 below before loading the new pack so leftover RAM from previous builds is completely cleared.

> [!CAUTION]
> **SECURITY WARNING — malicious GitHub comments**
>
> Attackers have posted fake USB troubleshooting instructions in this repository's issue threads to trick users into running malicious PowerShell commands. **Do not copy and run commands from untrusted comments, especially those that download and immediately execute remote scripts (e.g. `Invoke-RestMethod` combined with `Invoke-Expression`, or their aliases).** A confirmed example used the malware-delivery domain `syslog[.]sbs` ([ThreatFox security report](https://threatfox.abuse.ch/ioc/2109388/)).
>
> Use only the installer, APK and documented commands published by this repository's maintainer. Report suspicious comments instead of running them. If you've already executed a suspicious command, disconnect the affected computer from the network, treat it as potentially compromised, scan it using trusted security software, and secure your accounts from a clean device.

## ⚠️ Disclaimer — Use at Your Own Risk

> [!CAUTION]
> **Unofficial, experimental software — not affiliated with, endorsed by, or supported by Sony.** Provided **AS IS**, without warranty of any kind. Camera modifications can cause freezes, recording failure, overheating, corrupted footage, or equipment issues. RAM-only operation is designed to be reversible, but does not guarantee safety or recovery.
>
> - **Sony A7 III (`ILCE-7M3`), Firmware `4.04` ONLY.** Never run on other models or firmware versions.
> - **Test on non-critical shoots first.** Use a charged battery, keep backups, and never unplug USB or pull the battery during an active transfer or recording.
> - **Return to stock (Full Cold Reset):** power OFF, remove the battery, flip the power switch **ON for 5 seconds** (drains internal capacitor), flip **OFF**, wait **10 seconds**, then reinsert the battery.

## Camera-Verified Proof

| MODS Tab | Pro 422 Advanced Submenu |
|---|---|
| ![MODS Tab](docs/images/mods_tab.jpg) | ![Pro 422 Advanced](docs/images/pro422_advanced_menu.jpg) |

| Cinema HUD (Red REC Frame + 9:16 Guide) | Film Sims 3D + Cinema HUD (Zero-Blink GPU) |
|---|---|
| ![Cinema HUD REC + Guides](docs/images/cinema_hud_rec_guides.jpg) | ![Film Sims 3D + Guides](docs/images/filmsims3d_cinema_hud_live.jpg) |

## Packs & Included Mods

**[docs/STATUS.md](docs/STATUS.md) is the one place that lists the current pack, every hash and every open item.** This page does not pin hashes: `build_custom_pack.py` and `tools/cinema/build_experimental_pack.py` write them.

- **Cinema Update — Stable (`experimental/cinema_update/`):** *(recommended — Pro 422 Advanced, Cinema HUD, **Face Track 120p**, Film Sims 3D, Recipe Lab, shared reload-safe `PRH1` GPU hub, zero-blink Photo & Movie overlays, zero background threads, and `ERR 25` fix)*
- **Previous stable pack (repo root):** Pro 422 Bitrate, earlier Recipe Lab build.

| Mod | What it does | Status |
|---|---|---|
| **Pro 422 Advanced** | Per-mode H.264 High 4:2:2 10-bit (`4K 24p/30p`, `HD 24p/30p/60p/120p`: Stock / 100M / 150M / 194M / 200M) + optional `v7h` oversampled APS-C 1080p 60p | Camera-verified |
| **Cinema HUD** | Recording red frame (Off / Thin / Medium / Thick, optional blink) + `1:1` / `4:5` / `9:16` framing guides via shared GPU `postRender` hub (**zero blink, zero threads**) | Camera-verified |
| **Face Track 120p** | Unlocks real-time **Face Detection & Face Priority AF** in `XAVC S HD 120p / 100p` (live view + recording, works alongside Pro 422 Advanced 200M) | Camera-verified |
| **Film Sims 3D** | 56 hardware 3D-LUT looks (video & JPEG), zero-blink GPU banner (Photo & Movie), two-tier DRAM decay guard (`ERR 25` fix), zero threads, clean BYPASS stock restore on OFF | Camera-verified |
| **Recipe Lab** | 77 colour recipes (Creative Style / WB / DRO). Left/Right = recipe, Up/Down = group, ENTER locks. Zero-blink GPU banner (Photo & Movie), zero threads | Camera-verified |
| **6K 24p/30p** | Oversampled 1080p 24p/30p recording (follow activation steps below) | Camera-verified |
| **Remove NTSC/PAL Banner** | Suppresses the startup NTSC/PAL warning after an OFF/ON cycle | Camera-verified |
| **Arri Curves** | S-Log3 ARRI-style gamma curve (`bionz-x-research`) | Included as-is |
| **Full Touch Menu** | Touch navigation in Sony menus (not inside MODS) | Works |
| **Mods Tab Look** | MODS tab icon (always on) | Works |

**Key notes:**
- **Pro 422** outputs 10-bit coded 4:2:2 H.264 (the underlying sensor/ISP remains 8-bit; gains are higher bitrate, 4:2:2 chroma, and 10-bit coding precision). Camera playback cannot decode 4:2:2 10-bit — use VLC or DaVinci Resolve.
- **Face Track 120p:** Toggle **MODS → Face Track 120p → ON**, then enable **MENU → Camera 1 → Face/Eye AF Set. → Face/Eye Prty in AF → ON** (and **Face Dtct Frame Dsp → ON**). Switch Record Setting out of 120p and back once if needed to re-init the 120p sequence.
- **Cinema HUD**, **Film Sims 3D**, and **Recipe Lab** share a reload-safe GPU `GraphicsEngine::postRender` hub (`PRH1`) for zero-blink rendering in both Photo and Movie modes with zero background threads.
- **Diagnostics:** Run `sudo .venv/bin/python fetch_camera_logs.py` (macOS) or `.\.venv\Scripts\python.exe fetch_camera_logs.py` (Admin PowerShell) while the camera is still powered on to pull read-only RAM logs and auto-decode `ERR 25`.

### ⚠️ 6K 24p/30p — Mandatory Activation Steps

> [!WARNING]
> **DO NOT select or record in XAVC S 4K while `6K 24p/30p` is ON.** This mod is for oversampled Full HD (1080p) only.

1. Stop recording. Set File Format to **XAVC S HD** → **24p 50M** or **30p 50M** (NTSC).
2. Ensure **Pro 422 Advanced / Bitrate is OFF** (never enable both together).
3. Toggle **MENU → MODS → 6K 24p/30p** ON.
4. Switch physical power **OFF**, wait **5 seconds**, then switch **ON** (keep battery inserted). Repeat this OFF → 5 s → ON cycle after turning the mod OFF.

## Installation (macOS, Windows, Android)

### 1. Prepare the Camera (All Platforms — Required Steps)
1. **Verify model & firmware:** Confirm **ILCE-7M3 FW 4.04** (`MENU → Setup → Version`).
2. **Battery & SD cards:** Use a charged battery, back up footage, and remove SD cards (recommended on desktop; required on Android).
3. **Full Cold Reset (capacitor drain — required when updating from an older pack or if you ever saw `ERR 25`):**
   - Power **OFF** and **remove the battery**.
   - With the battery removed, flip the camera power switch **ON for 5 seconds** (drains the internal capacitor so DRAM fully clears).
   - Flip the power switch **OFF**, wait **10 seconds**, reinsert the battery, and power **ON**.
4. **Camera settings:** Set **Network → Bluetooth Function → Off** (power-cycle if it was on) and **Setup → USB Connection → Mass Storage**. Use a reliable USB data cable (not charge-only).

### 2. macOS
```bash
git clone https://github.com/DCMiner-80/a7iii-mods-private.git
cd a7iii-mods-private
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```
1. Connect camera and unmount only the verified *Sony DSC Media* disk (`diskutil list external` → `diskutil unmountDisk /dev/diskN`).
2. Preflight (must report `PREFLIGHT READY: detected 054C:0C02`):
   ```bash
   cd experimental/cinema_update
   ../../.venv/bin/python run_a7m3_ram_test.py --check
   ```
3. Load to RAM:
   ```bash
   sudo ../../.venv/bin/python run_a7m3_ram_test.py --run
   ```
4. Unplug USB → **MENU → tab 7 (MODS)**. Optional logs before power-off: reconnect USB, unmount, run `sudo ../../.venv/bin/python run_a7m3_ram_test.py --fetch-logs`.

### 3. Windows (Administrator PowerShell)
1. Install Python 3 (`Add Python to PATH`). Clone or download ZIP and open PowerShell **as Administrator** in the folder:
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Connect camera in Mass Storage mode. If needed, install **WinUSB** via [Zadig](https://zadig.akeo.ie/) *only* for Sony USB ID **`054C:0C02`** (and **`054C:0336`** in service mode).
3. Run preflight and load from `experimental\cinema_update\`:
   ```powershell
   ..\..\.venv\Scripts\python.exe run_a7m3_ram_test.py --check
   ..\..\.venv\Scripts\python.exe run_a7m3_ram_test.py --run
   ```

### 4. Android Mod Installer (USB OTG, Experimental)
**[Download Android Mod Installer — Cinema v0.8.4 APK](https://github.com/abetllacer/a7iii-mods-private/raw/refs/heads/main/downloads/A7IIIModsInstaller-Cinema-v0.8.4.apk)** *(source: [android-mod-installer](https://github.com/abetllacer/a7iii-mods-private/tree/1609d71f99ba04b081d733ab031871e57d545198/android))*

This debug APK includes the latest Cinema stability pack. GitHub Actions build, simulated transfer safety tests and embedded-payload verification passed; the updated Android APK still requires physical camera testing. SHA-256: `686356f65e83755a5df61a930a5d0a87e5fde5a1d03e40198ae1687e29f9420a`.

**Requirements:** Android 9+ phone with USB OTG support and a reliable USB-C / OTG data cable (not charge-only).

1. **Install the APK:** Download the APK above, tap the `.apk`, and allow *Install unknown apps* when prompted. If Android rejects the update because the debug signing key differs, preserve any installer logs and complete a Full Cold Reset before uninstalling the old APK.
2. **Prepare the camera:**
   - Confirm **ILCE-7M3 FW 4.04**, charged battery, and **remove both SD cards** (required for Android).
   - Perform the **Full Cold Reset (capacitor drain)** in Step 1 above before loading the new pack.
   - Set **Bluetooth Function = Off** (power-cycle if it was on) and **USB Connection = Mass Storage**.
3. **Connect & install:**
   - Plug the camera into your phone via USB OTG, open **A7 III MODS**, and tap **Allow** on Android's USB permission prompt.
   - Tap **Apply Cinema Mods** once and wait until the transfer finishes — do not unplug or tap again while transferring.
4. **Verify & finish:**
   - Unplug USB (keep battery inserted) and check **MENU → tab 7 (MODS)**.
   - Optional receipt check: reconnect USB within 5 minutes while the app is open and grant USB permission for automatic read-only verification.
   - Power OFF the camera, reinsert your SD cards, power ON, and test before important shoots.

### 5. Return to Stock / Troubleshooting
- **Return to stock (Full Cold Reset):** stop recording, power OFF, remove the battery, flip power **ON for 5 s** (capacitor drain), flip **OFF**, wait **10 s**, and reinsert the battery.
- **If Film Sims 3D shows `ERR 25`:** a quick battery pull can leave DRAM alive on the internal capacitor — run the **Full Cold Reset** above and reload.
- If an install fails, do not blindly retry — run `fetch_camera_logs.py` to save logs, perform a Full Cold Reset, and check drivers/USB cable.

## Build, Test & Development

The release packs are built from `src/`. `tools/buildenv.py` resolves every external path, so the build runs on any machine once the inputs are set:

```bash
make env     # show the resolved toolchain and firmware paths
make build   # rebuild every .mod
make test    # run the Unicorn/QEMU tests with pytest
make pack    # repack MLV2.TAR + libJit.so from components/
```

- Flags, third-party checkouts and firmware dumps: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
- Current pack, known test failures and open items: [docs/STATUS.md](docs/STATUS.md).
- CI runs `pytest` on every push and pull request (`.github/workflows/ci.yml`).

## Credits & Licensing

| Component | Credits |
|---|---|
| **MLV2, MODS Tab, USB-to-RAM Launcher (`run_a7m3_ram_test.py`, `mlv2_ram_launch.sh`), MLV2 Guard (`mlv2_guard.c`), SD-Boot Hook & Worker (`sd_boot_hook.c`, `sd_boot_ilce7m3.sh`), Arri Curves, Full Touch Menu, Mods Tab Look, A7 III FW 4.04 SMOD v2 Toolchain & QEMU `sony-a7m3` Target** | **[ivica00](https://github.com/ivica00)** & [AlphaPrism-dev/prism-research](https://github.com/AlphaPrism-dev/prism-research) (formerly `ivica00/bionz-x-research`) contributors (MIT) |
| **Recipe Lab** | **André Domingues ([voxivoid](https://github.com/voxivoid))** — [recipe-lab-sony-pmca](https://github.com/voxivoid/recipe-lab-sony-pmca) (GPL-3.0) |
| **Film Sims 3D** | **[nolan2628](https://github.com/nolan2628)** — [ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin) (GPL-3.0) |
| **Sony USB Transport** | **[ma1co](https://github.com/ma1co)** & [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) contributors (MIT) |
| **Pro 422 Advanced, Cinema HUD, Face Track 120p, 6K 24p/30p, Remove NTSC/PAL Banner, Zero-Blink GPU `postRender` & A7 III Integration** | **[Abet Llacer (abetllacer)](https://github.com/abetllacer)** & community contributors |

The combined work is distributed under **GPL-3.0** (the strictest of its parts); its text is in [`LICENSES/GPL-3.0.txt`](LICENSES/GPL-3.0.txt). Upstream GPL-3.0 and MIT licences remain in effect; see [`LICENSES/`](LICENSES/) (and the copy in [`share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/LICENSES/`](share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/LICENSES/)).
