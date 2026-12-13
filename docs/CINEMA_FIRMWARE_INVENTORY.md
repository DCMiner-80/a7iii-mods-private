# Cinema Update — Firmware & Resource Inventory (audit 2026-12-13)

Scope: everything examined for the Cinema Update feasibility audit. All firmware files were read only.
Paths are relative to the research workspace root (`Sony-A7III-10bit-Research/`), which is not in this repo;
the extracted firmware is never committed (`.gitignore`).

## 1. Firmware images (ILCE-7M3, FW 4.04)

| Component | Path | SHA-256 (first 16) | Size | Arch / load | Role |
|---|---|---|---|---|---|
| Updater | `~/Downloads/Update_ILCE7M3V404.dmg` | — | — | — | Source of everything below |
| eMMC image | `emulator/a7m3_inputs/emmc.img` | — | — | ext fs: rootfs @ `0xac00000`, `/usr` @ `0x2e000000` | Extracted read-only by `scratchpad/tools/extread.py` |
| RTOS `av-cam.bin` | `emulator/a7m3_inputs/av-cam.bin` | `e1b0f84e8323005a` | 18,449,784 | Thumb-2 PIC, VA `0x635c6000`, PA = VA − `0x60000000`, `LIRO` header | Sensor, CamCore, ISP, encoder tables, VDF display |
| `viewUnified2.so` | `emulator/a7m3_extracted_404/usr/lib/` | `f561a1e5fa0d10d5` | 10,854,816 | ARM ELF .so (Linux, im.elf) | View/UI layer, `WrapperSettingUtil`, `CmnFnWrapper`, ACT_ widgets |
| `libObj.so` | same | `1117453a969c9ded` | 19,825,596 | ARM ELF .so | Model registry (`@M0xx`), ViewManager, OBJRENDERER |
| `libmpr.so` | same | `16b0260a33748838` | 12,516,292 | ARM ELF .so | Movie recorder (MP4 boxes, `MprIfMcmd`) |
| `im.elf` | `emulator/a7m3_extracted_404/usr/bin/` | `de26c4b208d9d452` | 23,240 | ARM ELF exec | Host process for the UI libraries and libJit |
| `viewUnified3..8.so` | `usr/lib/` | see `inventory_elf.tsv` | — | ARM ELF .so | Further UI screens (viewUnified4 imports `isMovieRecording`) |
| Version string | `root/version.txt` | — | — | — | `37114_13.2026020901` |

The viewUnified2 / libObj / libmpr hashes match the 4.04 copies used by the production MODS pack builds.

## 2. Generated inventories (searchable)

| File (in `emulator/a7m3_extracted_404/`) | Lines | Content |
|---|---|---|
| `inventory_elf.tsv` | 447 | Every ELF in rootfs + /usr: path, size, SHA-256, type, DT_NEEDED |
| `root_files.txt` / `usr_files.txt` | 221 / 873 | Full file lists |
| `model_registry.txt` | 166 | `@M0xx` model ids ↔ names from libObj strings (e.g. `@M00B` modelCamera, `@M00D` modelMovieRec, `@M07F` modelRecRemainInfo, `@M096` modelInhWrapper, `@M09A` modelAudioLevelMeter) |
| `act_icons.txt` | 204 | All `ACT_Icon*` widget classes in viewUnified2/4 (Sony HUD elements) |
| `req_exec_callers.txt` | 171 | Every `requestModelExecute` call site in viewUnified2 with its command id |

## 3. Tools used

- Capstone Thumb-2 disassembly: `research/tenbit/scripts/avcam_re/thumbdis.py`, `pcrefs.py` (PC-relative index), `blscan.py`.
- ELF helpers (scratch, not committed): `syms.py` (demangled dynsym), `elfdis.py`, `pltmap.py`, `dis2.sh` (disassembly with PLT names), `callers.py`, `keyscan.py`.
- Unicorn (via `research/tools/re_venv`): all mod test suites.
- No Ghidra project exists in the workspace; no QEMU snapshot covers the UI or the RTOS display path.

## 4. Runtime evidence (earlier camera runs)

- RAM dumps: `experiments/.../camera_private/*_dump/mem_rt_t*.bin` (runtime tables), `CAMCORE_DUMP_20261209T025816Z_dump` (used by the Pro 422 tests).
- Camera-verified (physical): Pro 422 Bitrate rows 4K 200 / HD 194 / HD120 200, v7h HD60 (clips C0037–C0040 and 2026-12-08 set); Recipe Lab `requestModelExecute` cmds 0x12/0x26/0x5b and DRO via `vtable[0x44](0x27,…)`; movie OSD plane 640×480 RGBA4444 at PA ≥ `0xfe000000` (HANDOFF §4.32); Film Sims 3D colour changes appear in recordings.

## 5. Upstream sources consulted (data only)

| Repo | Revision | What was used |
|---|---|---|
| AlphaPrism-dev/prism-research | fetched 2026-12-13 | `docs/evidence/0505-av-cam-cc-3dlut-and-ec-gamma-pipeline.md` (a6400 CamCore 3D LUT, MOV/MON bank), open-gate notes; code search for `MonitorLut`, `IsSplit`, `SetNextFunctionValue` |
| nolan2628/ZVE10-Plugin | `07512df60e` | `src/zvp_native_bridge.c` `movie_is_recording()` calls `WrapperSettingUtil::isMovieRecording(obj, NULL)` from plugin code |
| ma1co/Sony-PMCA-RE | — | not needed beyond the existing transport |
| ivica00/bionz-x-research, voxivoid/recipe-lab-sony-pmca | local clone / earlier sessions | Recipe Lab command path (already camera-verified here) |

Related cameras (a6400, ZV-E10) were used only as pointers; every A7 III claim below was re-checked in the 4.04 binaries.
