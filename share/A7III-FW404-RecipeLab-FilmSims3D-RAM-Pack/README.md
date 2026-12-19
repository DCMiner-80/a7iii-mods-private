# Sony A7 III (ILCE-7M3) FW 4.04 — Recipe Lab + Film Sims 3D (RAM-only test pack)

An unofficial **community test pack**. It ports two existing projects to the A7 III and runs them inside the **MODS** tab of **Mod Loader v2** by ivica00:

- **Recipe Lab:** 77 colour recipes (Standard + 76 looks in 12 brand groups). Each recipe is applied through the camera's own Creative Style / WB / DRO settings.
- **Film Sims 3D:** 56 built-in 3D-LUT looks, applied in the camera's colour pipeline, so they show in live view and in recorded video and JPEGs.

**All of the hard work belongs to the original authors (see Credits).** I only ported and adapted their work to the A7 III and tested it on my own camera. Please send thanks and stars to them.

> **A7 III with firmware 4.04 ONLY.** Check MENU → Setup → Version. Do not run it on any other model or firmware.

---

## What's in the MODS tab

| Mod | What it does | Status on my A7 III |
|---|---|---|
| **Recipe Lab** | ON → left/right steps through the recipes, up/down jumps between brand groups, ENTER locks the look. A banner shows the current recipe. OFF returns to Standard / AWB / DRO Auto. | Works |
| **Film Sims 3D** | ON → left/right steps through the 56 looks, ENTER locks. OFF restores the stock colour. | Works |
| **Arri Curves** | S-Log3 ARRI-style curve (from bionz-x-research). | Included as-is |
| **Menu Touch Full** | Touch in MENU (from bionz-x-research). | Works in the normal Sony tabs; **can't touch rows inside the MODS tab yet** |
| **Mods Tab Look** | Draws the MODS tab icon (always on). | Works |

Notes:
- After you lock a look, the mod also locks itself on the next other button press, after about 10 s idle, or when you turn the mode dial.
- Switch Recipe Lab OFF before you switch Film Sims 3D ON, and the other way round. Both use the same camera hook.
- The mods write small text logs to the camera's RAM (`/tmp_bt/mods/*.log`). These go with everything else at a battery pull.

---

## How it runs (100% RAM-only)

- **Nothing is installed permanently.** The pack is sent over USB into RAM only.
- **Untouched:** `/setting`, `/etc/ld.so.preload`, `Backup.bin` and the firmware are never written.
- **Back to stock:** pull the battery for about 10 s at any time.

You still run this **at your own risk**. It's unofficial software, not affiliated with or endorsed by Sony. I've tested it on one camera only.

## Requirements

- Sony **A7 III, FW 4.04**.
- macOS, Linux or Windows with **Python 3**, plus `pip install pyusb libusb-package`.
- **Windows:** use Zadig to bind **WinUSB** to `054C:0C02`, and to `054C:0336` when the camera switches to service mode. Same procedure as the bionz-x-research A7 III test pack.

## Steps

1. On the camera:
   - Set **Network → Bluetooth Function → Off**.
   - Set **Setup → USB Connection → Mass Storage**.
   - Connect USB.
2. macOS only: eject or unmount the camera's drive first (`diskutil list external`, then `diskutil unmountDisk /dev/diskN` for the "Sony DSC Media" disk).
3. Run a preflight check. It's read-only and changes nothing:
   ```bash
   python3 run_a7m3_ram_test.py --check
   ```
4. Load the mods into RAM (use `sudo` on macOS/Linux), and type `YES` when asked:
   ```bash
   sudo python3 run_a7m3_ram_test.py --run
   ```
5. Unplug USB → **MENU** → the last tab, **MODS** → switch a mod ON.
6. Optional, to share logs with me: before powering off, reconnect USB in Mass Storage mode, unmount the drive again, then run:
   ```bash
   sudo python3 run_a7m3_ram_test.py --fetch-logs
   ```
   The logs go to `camera_logs/`. They contain no serial numbers.
7. Pull the battery to return to stock.

---

## Credits (thank you!)

- **ivica00, [bionz-x-research](https://github.com/ivica00/bionz-x-research)** (MIT): Mod Loader v2, the **MODS tab**, the USB-to-RAM launcher and transport, Menu Touch Full, Mods Tab Look, Arri Curves (Arrivederci), and the A7 III FW 4.04 research everything here stands on.
- **André Domingues (voxivoid), [recipe-lab-sony-pmca](https://github.com/voxivoid/recipe-lab-sony-pmca)** (GPL-3.0): the Recipe Lab app and all of its recipes. Recipe Lab here is a 1:1 port of its recipe table.
- **nolan2628, [ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin)** (GPL-3.0): the in-camera colour pipeline hook and the 56 built-in looks (ZPLOOK01). Film Sims 3D is a port of its filter feature.
- **ma1co, [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)** (MIT): the `pmca/` USB library used by the launcher.

## Licences and source

- **Licence of this pack:** Recipe Lab and Film Sims 3D are derived from GPL-3.0 projects, so these two mods and their source are distributed under **GPL-3.0** (`LICENSES/GPL-3.0.txt`). The MIT-licensed parts keep their MIT licence (`LICENSES/`).
- **Source:** the full source of my ports is in `source/`. It covers the mods, build scripts, Unicorn emulator tests and the pack builder.
  - Building needs clones of the upstream projects. Set `BIONZ_ROOT`, `ZVE10_PLUGIN` and `RECIPE_LAB_SRC`, plus `RE_PYTHON` for a Python with `ziglang`, `pyelftools` and `unicorn`.
  - Menu Touch Full also needs Homebrew LLVM clang.
- **Menu Touch Full in this pack:** built from bionz-x-research `76e5cd2` with a small RAM-only diagnostic log added and the live-view callback left out.

## Known limitations

- Menu Touch Full can't select rows inside the MODS tab yet. Use the buttons there.
- Tested only on my own A7 III (FW 4.04). Feedback and logs are welcome.

---

## Where the source code is

This folder is a release pack: binaries, manifests, licences and this README.
The source code is not copied here, so it cannot go stale. Use the repository
root:

- `src/` — the mod sources and their build scripts
- `pmca/` — the USB transport
- `run_a7m3_ram_test.py` — the loader
- `docs/DEVELOPMENT.md` — how to rebuild and test
