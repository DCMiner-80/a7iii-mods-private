# Cinema Update — Firmware Research Progress (checkpoint)

Last update: 2026-12-13. Branch `cinema-update` (not pushed, not merged).

## Coverage
| Area | Status | Where |
|---|---|---|
| Firmware extraction & inventory (447 ELF) | done | INVENTORY §1–2 |
| Recording state (`isMovieRecording` → `isInhOn` → model dispatch) | done (thread safety open) | AUDIT §1 |
| Sony HUD widgets & models | listed; numeric getters not traced | AUDIT §3, `act_icons.txt`, `model_registry.txt` |
| Encoder mode table (148 records, unique-key lookup `0x639f1eb6`) | done | AUDIT §2 |
| v7h power-cycle both ways | done, code fixed | CODE_AUDIT |
| Shutter step/read API | done | AUDIT §4 |
| Anti-flicker | strings only | AUDIT §4, U11 |
| CamCore 3D LUT MOV/MON | done (static + a6400 E0505) | AUDIT §5 |
| VDF monitor LUT → channel 8 `{B0 35 idx}` | done up to the queue; receiver unknown | AUDIT §5, U6 |
| Live-view pixel buffer | not found | U7 |
| Upstream cross-check | prism-research E0505 + code search; ZVE10-Plugin bridge | INVENTORY §5 |

## Changes made in this audit
- `src/pro_422_advanced/pro_422_advanced.c:195` — power-cycle warning for v7h in both directions (+ header comment).
- `src/pro_422_advanced/test_pro_422_advanced_unicorn.py` — test 18.
- Rebuilt `components/experimental/Pro422Advanced.mod` (6220 B, `39aac775…`) and the experimental pack
  (`MLV2.TAR` `58350bc2…`, `libJit.so` `5f976dda…`). Production `MLV2.TAR` `128439d9…`, `libJit.so` `9275ed72…`,
  `manifest.json` `b6457641…` unchanged.

## Tests run (re_venv)
Pro 422 Advanced 18/18, Cinema HUD 23/23, shutter 6/6, LUT 17/17, Pro422Bitrate 12/12, Sixk2430 10/10, experimental
launcher `--check` OK (no camera attached). Known pre-existing failures not touched: `movie_nr` test (mod removed earlier),
`test_sd_boot_qemu.py`.

## Round 2 (2026-12-13)
U5, U6, U8, U9 narrowed; see FEASIBILITY_AUDIT §6. No code changes, no camera runs.

## Next research steps (in order)
1. U5: **probe built** (2026-12-14): `research/tenbit/bkset_probe/` scans setting ids `0x01070000..0x01071bff` via
   libbackup `Backup_get_datasize`/`Backup_read` (read-only, canary + 2.5 s budget, 12 Unicorn tests). **Camera-confirmed 2026-12-16**: `0x01070c9a` = movie frame rate (RecFrameRate enum: 0 60P, 2 30P, 3 24P, 4 120P),
   `0x01070c9c` = file format (1 HD, 6 4K), `0x01070c9e` = bitrate class (0a 50M, 0e 100M). Backup_read from the libJit
   loader thread works (7168 ids in ~0.2 s). Full table: `research/tenbit/bkset_probe/README.md`. **Wired into Cinema HUD** (2026-12-16): Status Line "On + mode" (new default), `src/cinema_common/cinema_settings.h`,
   35/35 HUD tests. Not camera-tested: the display, and Backup_read from the keeper thread (T1).
2. U9: decode the int passed to the ISO/WB/iris/shutter `UserSetProperty` setters.
3. U6: identify the display driver IC behind VPH register `0x35` (datasheet/upstream) before any custom-LUT work.
4. U8 shutter step test mod.
