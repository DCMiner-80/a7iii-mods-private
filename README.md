# A7 III MODS Pack (`cinema-update`)

RAM-only Mod Loader v2 (`MLV2`) pack for the **Sony A7 III (`ILCE-7M3`), Firmware 4.04 only**. Adds a **MODS** tab (MENU → tab 7).

> [!CAUTION]
> - **Firmware `4.04` only** (other firmware versions fail closed / are unsupported).
> - **100% RAM-only — nothing is flashed.** Pulling the battery for **10–15 s** always restores stock firmware.
> - **Experimental branch (`cinema-update`):** test on non-critical shoots first. Keep **Bluetooth OFF** and **USB Connection = Mass Storage** when loading.
> - **4:2:2 10-bit clips** cannot play back on the camera LCD — use VLC or DaVinci Resolve.

## Camera-Verified Proof

| MODS Tab | Pro 422 Advanced Submenu |
|---|---|
| ![MODS Tab](docs/images/mods_tab.jpg) | ![Pro 422 Advanced](docs/images/pro422_advanced_menu.jpg) |

| Cinema HUD (Red REC Frame + 9:16 Guide) | Film Sims 3D + Cinema HUD (Zero-Blink GPU) |
|---|---|
| ![Cinema HUD REC + Guides](docs/images/cinema_hud_rec_guides.jpg) | ![Film Sims 3D + Guides](docs/images/filmsims3d_cinema_hud_live.jpg) |

## Included Mods

Pack (`experimental/cinema_update/`): `MLV2.TAR` `411ea459…` + `libJit.so` `5db72550…`

| Mod | Function | Status |
|---|---|---|
| **Pro 422 Advanced** | Per-mode 10-bit 4:2:2 (`4K 24p/30p`, `HD 24p/30p/60p/120p`: Stock / 100M / 150M / 194M / 200M) + optional `v7h` oversampled 1080p 60p | Verified |
| **Cinema HUD** | Red REC frame (Off / Thin / Medium / Thick, optional blink) + `1:1` / `4:5` / `9:16` guides via GPU `postRender` (zero blink) | Verified |
| **Film Sims 3D** | 56 hardware 3D-LUT looks (video & JPEG), zero-blink GPU banner, `ERR 25` DRAM decay fix, clean RAM wipe on OFF | Verified |
| **Recipe Lab** | 77 colour recipes (Creative Style / WB / DRO), zero-blink GPU movie banner | Verified |
| **6K 24p/30p** | Oversampled 1080p 24p/30p (locks out Pro 422 Advanced while ON) | Verified |
| **Remove NTSC/PAL Banner** | Removes the startup NTSC/PAL nag screen | Verified |
| **Arri Curves** | S-Log3 ARRI-style curve (`bionz-x-research`) | Included |
| **Full Touch Menu** | Touch navigation in Sony MENU tabs | Works |
| **Mods Tab Look** | MODS tab icon (always on) | Works |

## Quick Start (macOS)

```bash
git clone git@github.com:abetllacer/a7iii-mods-private.git
cd a7iii-mods-private
git checkout cinema-update
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Load to Camera
1. Set **Bluetooth Function = Off** and **USB Connection = Mass Storage**. Pull the battery 10–15 s, power ON, and plug in USB.
2. Unmount the camera's SD card (`diskutil unmountDisk /dev/diskN` for *Sony DSC Media* only).
3. Run:
   ```bash
   cd experimental/cinema_update
   sudo ../../.venv/bin/python run_a7m3_ram_test.py --run
   ```
4. Unplug USB → **MENU → tab 7 (MODS)**.
5. Optional logs (before power-off): reconnect USB, unmount, run `sudo ../../.venv/bin/python run_a7m3_ram_test.py --fetch-logs`.
6. **Return to stock:** pull the battery for 10–15 s.

*(Windows: same script with Python + WinUSB driver, run as Administrator.)*

---

Credits: `MLV2`, Arri Curves & Menu Touch by ivica00 (`bionz-x-research`, MIT); `sony-pmca-re` by ma1co (MIT); Recipe Lab by `voxivoid`; Film Sims 3D looks from ZVE10 Plugin. Licences in `share/…/LICENSES/`.
