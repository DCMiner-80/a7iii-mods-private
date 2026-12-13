# Cinema Update — automated test report (2026-12-13)

All runs offline on the Mac, with `research/tools/re_venv` (Python 3, unicorn, capstone, ziglang) unless noted.
**Nothing here was run on a camera.** Unicorn runs the real mod code against the real 4.04 `av-cam.bin`
(plus stock runtime tables from the 2026-12-09 camera RAM dump where the v7h rows live); sensor, ISP, encoder
and display are not emulated, so these tests cannot show image quality, recorded bitrate or recording stability.

## New code

| Suite | Result | What it covers |
|---|---|---|
| `src/cinema_hud/test_cinema_hud_unicorn.py` | **23/23 pass** | header + submenu, 1 relocation, read-only maps, no plane → no draw/no query, standby/recording frame, 3 thicknesses, blink, erase on stop, guide geometry and write bounds, thirds/cross, Pro 422 / FS3D status text, unknown firmware → `P422 ?`, busy-screen heuristic, Rec Detect Off, OFF erases everything, OFF with plane gone writes nothing, plane moves, Sony repaint, 10× ON/OFF, single keeper thread, cfg callback, query fingerprint mismatch fails closed |
| `src/pro_422_advanced/test_pro_422_advanced_unicorn.py` | **17/17 pass** | submenu (6 rows), variant 0 == firmware stock for all 198 blocks, defaults == production Pro 422 Bitrate bytes, OFF restores the exact image, every mode × option changes only that mode's 5 blocks (+168 v7h only for `194M+v7h`), bitrate/CPB bytes per option, live option change writes only the differing block, change while recording deferred, ON while recording refused, OFF while recording still restores, fingerprint mismatch counts as recording, refusals (LIRO, G+0x3c, 6K lockout, unknown bytes), rollback after a failed write at 4 positions, accepts a pack already patched by Pro 422 Bitrate, out-of-range option → default, power-cycle note logged once, idempotent ON |
| `tools/cinema/test_shutter_angle.py` | **6/6 pass** | `cinema_shutter.h` compiled for the host vs. Python on 17 rates × 723 angles, never > 360°, spot values, invalid input, all presets × all A7 III capture rates, CLI |
| `tools/lut/test_cube_tool.py` | **17/17 pass** | 19 malformed `.cube` cases rejected (size, row count, NaN/inf, range, 1D, duplicates, keyword order, domain, empty), file-size limit, binary input, round trip, resample keeps identity, S-Log3 curve points (420→0.18, 95→0), gamut matrix keeps white, grey ramp neutral and monotonic, mid-grey, `.a7lut` 5-slot round trip, slot limits, corruption/CRC, CLI flow |
| `tools/cinema/build_experimental_pack.py` | **pass** | all 9 mods validate (header, FNV, RLC1); no two mods share a hook address; ≤ 16 mods; Pro422Bitrate never packed with Pro422Advanced; production `MLV2.TAR`/`libJit.so`/`manifest.json`/launcher byte-identical before and after; `libJit.so` differs from the template only in the 64-byte digest |
| experimental launcher `--check` (repo `.venv`) | **pass** | `Bundle OK` for `MLV2.TAR adde8394…` / `libJit.so 47d85524…`; no camera attached (`USB 054C devices: none`) |

Recording-mode validation matrix (Pro 422 Advanced, from the tests and `gen_p422a_table.py`):

| Mode | Stock | 422 100M | 422 150M | 422 194M | 422 200M | 194M+v7h |
|---|---|---|---|---|---|---|
| 4K 23.976p | stock bytes | br 97M, HRD 100M / CPB 104 Mbit — **not camera-tested** | camera-verified (150.9 Mb/s) | — | camera-verified (201–203 Mb/s) **default** | — |
| 4K 29.97p | stock bytes | same as above, not camera-tested | camera-verified | — | camera-verified **default** | — |
| HD 23.976p | stock bytes | not camera-tested | — | camera-verified **default** | — | — |
| HD 29.97p | stock bytes | not camera-tested | — | camera-verified **default** | — | — |
| HD 59.94p | stock bytes | not camera-tested | — | camera-verified | — | camera-verified (needs power cycle) **default** |
| HD 119.88p | stock bytes | not camera-tested | — | — | camera-verified (199.8 Mb/s) **default** | — |

"Camera-verified" means the same bytes were recorded and measured with Pro 422 Bitrate earlier (docs/PRO_422_BITRATE.md);
the new per-mode selection logic itself has not run on a camera. Combinations not in the table are not offered.

## Regression (existing mods)

| Suite | Result |
|---|---|
| `src/pro_422_bitrate/test_pro_422_bitrate_unicorn.py` | 12/12 pass |
| `src/film_sims_3d/test_film_sims_3d_unicorn.py` | pass |
| `src/recipe_lab/test_recipe_lab_unicorn.py` | pass |
| `src/menu_touch_full/test_mtf_v2_unicorn.py build` | pass (after rebuilding the gitignored `build/`, which still held the pre-rename mod; the rebuilt `.mod` is byte-identical to `components/MenuTouchFull.mod`) |
| `src/sixk_2430/test_sixk_2430_unicorn.py` | 10/10 pass |
| `src/tv_nag/test_no_tv_nag_unicorn.py` | pass |
| `src/sd_boot/test_sd_boot_hook_unicorn.py` | 6/6 pass |
| `test_run_a7m3_ram_test.py` | 5/5 pass |
| `src/movie_nr/test_movie_nr_unicorn.py` | **not run**: needs `components/NRMedium.mod`, removed from the pack in `185774b` (stale test, pre-existing) |
| `src/sd_boot/test_sd_boot_qemu.py` | **fails** (pre-existing, unrelated: boot 1 passes, auto SD-boot never reaches `A7M3_SD_INSTALLED`; SD boot is not in the pack) |

## Not covered offline

- Whether `isMovieRecording` is safe to call from the HUD's own thread (camera test 1).
- Real OSD behaviour: Sony repaint timing, menus, DISP changes, HDMI/EVF (camera tests 2–4).
- Encoder behaviour of the per-mode options and the "422 100M" rows (camera test 6).
- QEMU integration of the new mods (the A7 III QEMU emulator was not run for this update).
