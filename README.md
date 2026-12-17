# A7 III MODS pack (private — `cinema-update` branch)

RAM-only Mod Loader v2 (`MLV2`) pack for the **Sony A7 III (ILCE-7M3), firmware 4.04 only**. It adds a **MODS** tab (MENU → tab 7). Nothing is flashed: pull the battery for ~10–15 s and the camera is stock again.

- **`cinema-update` experimental pack (`experimental/cinema_update/`):** `MLV2.TAR` `411ea459…` + `libJit.so` `5db72550…`
- **Production `main` pack (repo root, untouched on this branch):** `MLV2.TAR` `128439d9…` + `libJit.so` `9275ed72…`

## Mods in the `cinema-update` pack

| Mod | What it does | Status |
|---|---|---|
| **Pro 422 Advanced** | Per-mode H.264 High 4:2:2 10-bit submenu (`4K 24p/30p`, `HD 24p/30p/60p/120p`): pick Stock / 100M / 150M / 194M / 200M per mode + optional `v7h` oversampled APS-C 1080p 60p. Replaces `Pro 422 Bitrate`. | Camera-verified |
| **Cinema HUD** | Recording red frame (Off / Thin / Medium / Thick, optional blink) + social framing guides (`1:1`, `4:5`, `9:16`). Rendered on Sony's GPU via `GraphicsEngine::postRender` (**zero blink**, 0 `.text` hooks, 0 `/dev/mem` writes). | Camera-verified |
| **Film Sims 3D** | 56 hardware 3D-LUT looks, baked into video and JPEG. Zero-blink GPU `postRender` movie banner, two-tier DRAM decay guard (fixes `ERR 25` on 11-bit decayed RAM), and clean 32 KiB RAM wipe on OFF. | Camera-verified |
| **Recipe Lab** | 77 colour recipes via Creative Style / WB / DRO. ON → Left/Right = recipe, Up/Down = brand group, ENTER locks. Zero-blink GPU `postRender` movie banner. | Camera-verified |
| **6K 24p/30p** | Oversampled 1080p 24p/30p toggle (locks out Pro 422 Advanced while ON). | Camera-verified |
| **Remove NTSC/PAL Banner** | Suppresses the startup NTSC/PAL nag banner. | Camera-verified |
| **Arri Curves** | S-Log3 ARRI-style curve (`bionz-x-research`). | Included as-is |
| **Full Touch Menu** | Touch navigation in Sony MENU tabs (not inside MODS). | Works |
| **Mods Tab Look** | Draws the MODS tab icon (always on). | Works |

**Notes:**
- **Cinema HUD**, **Film Sims 3D**, and **Recipe Lab** chain cleanly on `GraphicsEngine::postRender` (all three can run together with zero blink in Movie mode; Film Sims 3D and Recipe Lab also include a built-in Picture Effect guard).
- **Pro 422** 10-bit 4:2:2 clips need a 4:2:2 10-bit player (VLC, DaVinci Resolve); the camera's built-in playback cannot decode 4:2:2 10-bit.

## Install on a new computer (macOS)

```bash
git clone git@github.com:abetllacer/a7iii-mods-private.git
cd a7iii-mods-private
git checkout cinema-update
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python experimental/cinema_update/run_a7m3_ram_test.py --check
```

`--check` is read-only: it verifies the pack hashes and that the camera is visible on USB.

## Run on the camera (`cinema-update`)

1. Camera: **Bluetooth Function = Off** (power-cycle once if it was on). **USB Connection = Mass Storage** (MTP is refused). Pull the battery ~10–15 s, power on, and connect USB.
2. Unmount the camera's disks (only volumes named *Sony DSC Media*): `diskutil list`, then `diskutil unmountDisk /dev/diskN`.
3. Load the experimental pack to RAM:
   ```bash
   cd experimental/cinema_update
   sudo ../../.venv/bin/python run_a7m3_ram_test.py --run
   ```
4. Unplug USB, MENU → tab 7 **MODS**.
5. Optional, before power-off: plug back in (Mass Storage), unmount, and run:
   ```bash
   sudo ../../.venv/bin/python run_a7m3_ram_test.py --fetch-logs
   ```
   (Read-only; copies the mod logs to `experimental/cinema_update/camera_logs/`.)
6. Back to stock: pull the battery ~10–15 s.

Windows: the same launcher works with Python + a libusb (WinUSB) driver for the camera's Mass Storage device, run as Administrator.

## Adding or changing a mod

- Mod sources: `src/<mod>/` (`build_<mod>.py`, Unicorn tests `test_*_unicorn.py`). Experimental builds go into `components/experimental/`.
- `python3 tools/cinema/build_experimental_pack.py` rebuilds `experimental/cinema_update/` (`MLV2.TAR`, `libJit.so`, `manifest.json`, and launcher pins) without touching the production pack.
- Some build scripts still point at reference repos on the original Mac (`ZVE10-Plugin`, `bionz-x-research`, unpacked FW `4.04`). Installing and running needs none of them; only rebuilding those mods does.
- Record each change, pack hashes, and camera results in `HANDOFF.md` / `HANDOFF_OSD_BLINK.md`, then commit.

## Layout

| Path | What |
|---|---|
| `experimental/cinema_update/` | Built `cinema-update` experimental pack (`MLV2.TAR`, `libJit.so`, `manifest.json`, `run_a7m3_ram_test.py`) |
| `MLV2.TAR`, `libJit.so`, `manifest.json` | Production `main` pack (kept untouched on `cinema-update`) |
| `components/`, `components/experimental/` | Built `.mod` files + loader core (`core.bin`, `guard`, templates) |
| `src/` | Sources & Unicorn tests for `pro_422_advanced`, `cinema_hud`, `film_sims_3d`, `recipe_lab`, `sixk_2430`, `tv_nag`, `menu_touch_full`, `guard` |
| `pmca/` | `sony-pmca-re` USB transport (MIT) |
| `share/` | Shareable community pack (README + licences) |
| `HANDOFFS.md` | **Start here:** current state, open issues, roadmap, rules |
| `HANDOFF.md`, `HANDOFF_OSD_BLINK.md`, `HANDOFF_MENU_TOUCH.md` | Full build/test history and firmware renderer notes |

Credits: Mod Loader v2 and Arri Curves / Menu Touch by ivica00 (`bionz-x-research`, MIT); `sony-pmca-re` by ma1co (MIT); Recipe Lab port of `voxivoid/recipe-lab-sony-pmca`; Film Sims 3D looks from the ZVE10 plugin. Licences in `share/…/LICENSES/`.
