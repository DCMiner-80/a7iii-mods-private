# Sony A7 III MODS

Experimental, RAM-only Mod Loader v2 (`MLV2`) pack for the **Sony A7 III (`ILCE-7M3`), Firmware 4.04 only**. Adds a **MODS** tab (`MENU → tab 7`) without flashing camera firmware.

> [!WARNING]
> **Known stability issue — Film Sims 3D & Recipe Lab**
>
> Both mods may cause unexpected camera restarts, which can interrupt recording and clear the RAM-loaded mods. I've been working on several fixes, but intermittent restarts still occur, and I'm still investigating the underlying cause.
>
> For now, use these mods only for testing, personal projects, or non-critical shoots where an unexpected restart is acceptable. **Keep both mods disabled during important weddings, paid shoots, live events, or any recording that cannot be repeated.** Camera-verified functionality does not mean long-term stability is guaranteed.

## ⚠️ Disclaimer — Use at Your Own Risk

> [!CAUTION]
> **Unofficial, experimental software — not affiliated with, endorsed by, or supported by Sony.** Provided **AS IS**, without warranty of any kind. Camera modifications can cause freezes, recording failure, overheating, corrupted footage, or equipment issues. RAM-only operation is designed to be reversible, but does not guarantee safety or recovery.
>
> - **Sony A7 III (`ILCE-7M3`), Firmware `4.04` ONLY.** Never run on other models or firmware versions.
> - **Test on non-critical shoots first.** Use a charged battery, keep backups, and never unplug USB or pull the battery during an active transfer or recording.
> - **Return to stock:** power OFF, pull the battery for **10–15 s**, then reinsert.

## Camera-Verified Proof

| MODS Tab | Pro 422 Advanced Submenu |
|---|---|
| ![MODS Tab](docs/images/mods_tab.jpg) | ![Pro 422 Advanced](docs/images/pro422_advanced_menu.jpg) |

| Cinema HUD (Red REC Frame + 9:16 Guide) | Film Sims 3D + Cinema HUD (Zero-Blink GPU) |
|---|---|
| ![Cinema HUD REC + Guides](docs/images/cinema_hud_rec_guides.jpg) | ![Film Sims 3D + Guides](docs/images/filmsims3d_cinema_hud_live.jpg) |

## Packs & Included Mods

- **Latest Cinema Update (`experimental/cinema_update/`):** `MLV2.TAR` `5deb0644…` + `libJit.so` `00d8b7a3…` *(recommended — includes Pro 422 Advanced, Cinema HUD, **Face Track 120p**, zero-blink GPU overlays, and Film Sims 3D `ERR 25` fix)*
- **Previous stable pack (repo root):** `MLV2.TAR` `128439d9…` + `libJit.so` `9275ed72…`

| Mod | What it does | Status |
|---|---|---|
| **Pro 422 Advanced** | Per-mode H.264 High 4:2:2 10-bit (`4K 24p/30p`, `HD 24p/30p/60p/120p`: Stock / 100M / 150M / 194M / 200M) + optional `v7h` oversampled APS-C 1080p 60p | Camera-verified |
| **Cinema HUD** | Recording red frame (Off / Thin / Medium / Thick, optional blink) + `1:1` / `4:5` / `9:16` framing guides via GPU `postRender` (**zero blink**) | Camera-verified |
| **Face Track 120p** | Unlocks real-time **Face Detection & Face Priority AF** in `XAVC S HD 120p / 100p` (live view + recording, works alongside Pro 422 Advanced 200M) | Camera-verified |
| **Film Sims 3D** | 56 hardware 3D-LUT looks (video & JPEG), zero-blink GPU movie banner, two-tier DRAM decay guard (`ERR 25` fix), clean 32 KiB RAM wipe on OFF | Camera-verified; known restart risk |
| **Recipe Lab** | 77 colour recipes (Creative Style / WB / DRO). Left/Right = recipe, Up/Down = group, ENTER locks. Zero-blink GPU movie banner | Camera-verified; known restart risk |
| **6K 24p/30p** | Oversampled 1080p 24p/30p recording (follow activation steps below) | Camera-verified |
| **Remove NTSC/PAL Banner** | Suppresses the startup NTSC/PAL warning after an OFF/ON cycle | Camera-verified |
| **Arri Curves** | S-Log3 ARRI-style gamma curve (`bionz-x-research`) | Included as-is |
| **Full Touch Menu** | Touch navigation in Sony menus (not inside MODS) | Works |
| **Mods Tab Look** | MODS tab icon (always on) | Works |

**Key notes:**
- **Pro 422** outputs 10-bit coded 4:2:2 H.264 (the underlying sensor/ISP remains 8-bit; gains are higher bitrate, 4:2:2 chroma, and 10-bit coding precision). Camera playback cannot decode 4:2:2 10-bit — use VLC or DaVinci Resolve.
- **Face Track 120p:** Toggle **MODS → Face Track 120p → ON**, then enable **MENU → Camera 1 → Face/Eye AF Set. → Face/Eye Prty in AF → ON** (and **Face Dtct Frame Dsp → ON**). Switch Record Setting out of 120p and back once if needed to re-init the 120p sequence.
- **Cinema HUD**, **Film Sims 3D**, and **Recipe Lab** use chained `GraphicsEngine::postRender` overlays for zero-blink rendering in Movie mode. Film Sims 3D and Recipe Lab remain experimental and may cause unexpected restarts; see the stability warning above.
- **Diagnostics:** Run `sudo .venv/bin/python fetch_camera_logs.py` (macOS) or `.\.venv\Scripts\python.exe fetch_camera_logs.py` (Admin PowerShell) while the camera is still powered on to pull read-only RAM logs and auto-decode `ERR 25`.

### ⚠️ 6K 24p/30p — Mandatory Activation Steps

> [!WARNING]
> **DO NOT select or record in XAVC S 4K while `6K 24p/30p` is ON.** This mod is for oversampled Full HD (1080p) only.

1. Stop recording. Set File Format to **XAVC S HD** → **24p 50M** or **30p 50M** (NTSC).
2. Ensure **Pro 422 Advanced / Bitrate is OFF** (never enable both together).
3. Toggle **MENU → MODS → 6K 24p/30p** ON.
4. Switch physical power **OFF**, wait **5 seconds**, then switch **ON** (keep battery inserted). Repeat this OFF → 5 s → ON cycle after turning the mod OFF.

## Installation (macOS, Windows, Android)

### 1. Prepare the Camera (All Platforms)
- Verify **ILCE-7M3 FW 4.04** (`MENU → Setup → Version`).
- Charge battery, back up footage, remove SD cards (recommended on desktop; required on Android).
- Cold reset: power OFF, pull battery **10–15 s**, reinsert, power ON.
- Set **Network → Bluetooth Function → Off** (power-cycle if it was on) and **Setup → USB Connection → Mass Storage**. Use a reliable USB data cable.

### 2. macOS
```bash
git clone https://github.com/abetllacer/a7iii-mods-private.git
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
**[Download Android Mod Installer APK (Google Drive)](https://drive.google.com/file/d/1VVinSXCSQR8FPWaQTiIj3adQPrvwd5h8/view?usp=sharing)** *(source on [`android-mod-installer`](https://github.com/abetllacer/a7iii-mods-private/tree/android-mod-installer/android))*

**Requirements:** Android 9+ phone with USB OTG support and a reliable USB-C / OTG data cable (not charge-only).

1. **Install the APK:** Download from the Google Drive link above, tap the `.apk`, and allow *Install unknown apps* when prompted.
2. **Prepare the camera:**
   - Confirm **ILCE-7M3 FW 4.04**, charged battery, and **remove both SD cards** (required for Android).
   - Pull the battery for **10–15 s**, reinsert, and power ON.
   - Set **Bluetooth Function = Off** (power-cycle if it was on) and **USB Connection = Mass Storage**.
3. **Connect & install:**
   - Plug the camera into your phone via USB OTG, open **A7 III MODS**, and tap **Allow** on Android's USB permission prompt.
   - Tap **Apply Mods** once and wait until the transfer finishes — do not unplug or tap again while transferring.
4. **Verify & finish:**
   - Unplug USB (keep battery inserted) and check **MENU → tab 7 (MODS)**.
   - Optional receipt check: reconnect USB within 5 minutes while the app is open and grant USB permission for automatic read-only verification.
   - Power OFF the camera, reinsert your SD cards, power ON, and test before important shoots.

### 5. Return to Stock / Troubleshooting
- **Return to stock:** stop recording, power OFF, pull battery **10–15 s**, reinsert.
- If an install fails, do not blindly retry — save logs, perform a cold reset, and check drivers/USB cable.

## Credits & Licensing

| Component | Credits |
|---|---|
| **MLV2, MODS Tab, USB-to-RAM Launcher (`run_a7m3_ram_test.py`, `mlv2_ram_launch.sh`), MLV2 Guard (`mlv2_guard.c`), SD-Boot Hook & Worker (`sd_boot_hook.c`, `sd_boot_ilce7m3.sh`), Arri Curves, Full Touch Menu, Mods Tab Look, A7 III FW 4.04 SMOD v2 Toolchain & QEMU `sony-a7m3` Target** | **[ivica00](https://github.com/ivica00)** & [AlphaPrism-dev/prism-research](https://github.com/AlphaPrism-dev/prism-research) (formerly `ivica00/bionz-x-research`) contributors (MIT) |
| **Recipe Lab** | **André Domingues ([voxivoid](https://github.com/voxivoid))** — [recipe-lab-sony-pmca](https://github.com/voxivoid/recipe-lab-sony-pmca) (GPL-3.0) |
| **Film Sims 3D** | **[nolan2628](https://github.com/nolan2628)** — [ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin) (GPL-3.0) |
| **Sony USB Transport** | **[ma1co](https://github.com/ma1co)** & [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) contributors (MIT) |
| **Pro 422 Advanced, Cinema HUD, Face Track 120p, 6K 24p/30p, Remove NTSC/PAL Banner, Zero-Blink GPU `postRender` & A7 III Integration** | **[Abet Llacer (abetllacer)](https://github.com/abetllacer)** & community contributors |

Upstream GPL-3.0 and MIT licences remain in effect; see [`LICENSES/`](LICENSES/) (and [`share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/LICENSES/`](share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/LICENSES/)).
