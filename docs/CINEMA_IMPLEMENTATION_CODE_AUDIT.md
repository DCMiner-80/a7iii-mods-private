# Cinema Update — Implementation Code Audit (2026-12-13)

Every experimental source on `cinema-update`, checked against the 4.04 binaries ([feasibility audit](CINEMA_FIRMWARE_FEASIBILITY_AUDIT.md)).
Classes: Correct and evidence-backed / Partially correct / Uses an unverified assumption / Targets an incorrect interface /
Requires redesign / Fundamentally incompatible.

## Summary

| File | Class | Key points |
|---|---|---|
| `src/pro_422_advanced/gen_p422a_table.py` | Correct and evidence-backed | Row/rate/CPB offsets = record `+0x25/+0x38/+0x3c/+0x44` of the unique-key table `0x63e34054` (re-derived this audit); variant 0 = firmware bytes (test 02); forbidden set line 23 |
| `src/pro_422_advanced/pro_422_advanced.c` | Partially correct → **fixed** | Power-cycle warning only for v7h on (line 194 before). Now `:195` logs both ways. Standby gate `:202/:210` depends on an unverified thread assumption |
| `src/pro_422_advanced/p4a_trampoline.S` | Correct | `p4a_vu_api` relocated by RLC1 to `isMovieRecording`, fingerprint-checked before use |
| `src/cinema_hud/cinema_hud.c` | Uses an unverified assumption | Query from a non-UI thread (`:279`, thread spawned `:393`); overlay-busy heuristic (`:207`, `:292`); FPS not shown (`:136`, honest) |
| `src/cinema_hud/cinema_hud_trampoline.S` | Correct | thread spawn + API table |
| `src/cinema_common/cinema_geom.h` | Uses an unverified assumption | 16:9 image = 640×405 at y 37 (`:17`) |
| `src/cinema_common/cinema_sys.h` | Correct and evidence-backed | movie plane found by `/proc/self/maps` (640×480×2 at PA ≥ `0xfe000000`), camera-verified 2026-12-08 |
| `src/cinema_common/cinema_draw.h` | Correct | RGBA4444 colours, bounds-clipped (E) |
| `src/cinema_common/cinema_shutter.h` | Correct (maths) | 32-bit only; not wired to any camera setter |
| `src/cinema_common/cinema_aeabi.S` | Correct | division helpers |
| `tools/cinema/shutter_angle.py` | Correct and evidence-backed | formula and nearest-stock list, 6 tests |
| `tools/lut/cube_tool.py` | Correct | offline only; `.a7lut` has no camera consumer (labelled so) |
| `tools/cinema/build_experimental_pack.py` | Correct | never packs Pro422Bitrate with Pro422Advanced (`:28`, `:52`); production hashes asserted unchanged |

## Details

### pro_422_advanced.c
- `:27-28`, `:135-146` — LIRO header, `G+0x3c` (`0x6433ccac`) read-only, 6K signature `0x63957624` read-only. Correct.
- `:150-161` — classifies every block as one of its variants before writing; unknown bytes → −6, nothing written. Correct.
- `:165-183` — write, read back, roll back on failure. Correct (E: rollback tests).
- **`:195` (fixed)** — before: `if (!v7h_was && v7h_will) log_line("p4a_cycle", 1)`. v7h holds two RTOS `.text`
  patches (`0x63d42274`, `0x63934dde`), so switching it **off** also needs the power-switch cycle before the RTOS
  stops running the cached patched code. Now `if (v7h_was != v7h_will) log_line("p4a_cycle", v7h_will)`.
  New test `test_18_cycle_logged_when_v7h_turns_off`. Rebuilt: `Pro422Advanced.mod` 6220 B `39aac775…`.
- `:101-107`, `:202`, `:210` — `recording_now()` fails closed on a fingerprint mismatch (treated as recording). The call
  itself is valid with null arguments (`isInhOn` ignores r0/r1, S). Whether it is safe from the core's config callback
  thread is unverified → camera test T1.

### cinema_hud.c
- `:279` `is_rec(0u, 0u)` — argument use is correct (S). **Unverified assumption:** calling Sony's model query from the
  keeper thread at 4 Hz. Mitigations already in place: option `Rec Detect: Off` never calls it; fingerprint check.
  Alternative if T1 shows trouble: hook a UI-thread widget (`ACT_IconMediaMovieRec` / `ACT_IconBattery_Rec`
  `UserSetProperty`) instead of polling.
- `:83-84`, `:137-142` — Pro 422 indicator reads all 6 rows for the "patched?" decision, but only labels 4K24, HD24 and
  HD120 rates. With Pro 422 Advanced per-mode options this can show `P422` with no rate (e.g. only 4K30 patched).
  **Partially correct**, left as is (cosmetic; noted for v2).
- `:136` — `FPS --`: correct (no runtime source located; never guessed). Source to wire later: encoder record pointer
  `[obj+0x7e0]` (frame code `+0x0c`) once its owner is found.
- `:203-225` — overlay-busy heuristic (36 of 48 opaque samples). Unverified; camera step H4.
- `:350-366` — OFF erases only on the still-mapped plane. Correct but not a guarantee (Sony repaints).

### cinema_geom.h
- `:16-19` — image area 640×405 at y 37 is an assumption from the 16:9 image centred in 640×480. One photo of the LCD
  with a guide on resolves it (T2).

### Not implemented (by design, no evidence-backed interface yet)
Auto shutter in-camera, LUT monitoring in-camera, numeric battery/temperature/ISO/WB/audio/remaining-time on the HUD.
Nothing speculative is enabled in the experimental pack.
