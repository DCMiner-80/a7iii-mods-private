# Cinema Update — final development report (2026-12-13)

Branch `cinema-update` (local, not pushed, not merged). Production pack unchanged:
`MLV2.TAR 128439d9…`, `libJit.so 9275ed72…`, `manifest.json b6457641…`.
Experimental pack: `experimental/cinema_update/` — `MLV2.TAR adde8394…`, `libJit.so 47d85524…`.
**No feature has been run on a camera.** Test details: `CINEMA_UPDATE_TEST_REPORT.md`; evidence and addresses:
`CINEMA_UPDATE_RESEARCH.md`; owner test steps: `CINEMA_UPDATE_CAMERA_TEST_GUIDE.md`.

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Recording Red Frame | **Ready for supervised camera testing** | In Cinema HUD. Source: Sony's `WrapperSettingUtil::isMovieRecording` (not REC key events), fingerprint-checked, failed query = recording. Thin/medium/thick, blink, erase on stop, redraw after Sony repaints. Draws only on the movie OSD plane (never recorded pixels). 23 Unicorn tests. Open: thread safety of that query from the HUD thread. |
| Pro 422 Advanced | **Ready for supervised camera testing** | Per-mode Stock / 422 + cap for 4K 24/30, HD 24/30/60/120; v7h only with HD 60p "194M+v7h". Defaults reproduce Pro 422 Bitrate byte-for-byte (those bytes are camera-verified). Changes refused while recording; 6K lockout, LIRO/G+0x3c checks, read-back and rollback kept. "422 100M" (stock HRD + 4:2:2) never camera-tested. 17 Unicorn tests. |
| Cinema HUD | **Implemented but partially verified** | Done: red frame, guides (2.39, 2.35, 4:3, 1:1, 4:5, 9:16, thirds, crosshair), REC/STBY + duration, Pro 422 and FS3D indicators with bitrate. Shown as `--` / not implemented: capture fps and format (property not traced), power-cycle warning (not detectable from RAM), battery, ISO, aperture, shutter angle, WB, audio, temperature (no traced read interface). Guide geometry rests on one unverified calibration assumption. |
| Auto Shutter Angle | **Blocked by insufficient evidence** | Shutter speed can be read (`GetShutterspeedValue`) but no supported set API was found, and writing unknown registers is ruled out. Shipped instead: shared `cinema_shutter.h` + `tools/cinema/shutter_angle.py` (all presets × all capture rates, S&Q uses capture fps, nearest nominal speed, never > 360°), 6 tests. |
| Custom LUT Monitoring | **Research only** | No display-only path was proven; Film Sims 3D changes recorded colour and was not reused. Shipped instead: `tools/lut/cube_tool.py` (strict `.cube` validation, resample, math-derived S-Log3/S-Gamut3.Cine → Rec.709 preview LUT, 5-slot `.a7lut` container), 17 tests. Not in the pack. |

## Deliverables

1. Source: `src/cinema_common/`, `src/cinema_hud/`, `src/pro_422_advanced/`, `tools/cinema/`, `tools/lut/`.
2. Experimental pack: `experimental/cinema_update/` (MLV2.TAR, libJit.so, manifest with `stable: false`, launcher copy
   with its own pins and the two new log files, BUILD_INFO.txt). Built mods also in `components/experimental/`.
3. Build: `src/*/build_*.py`, `tools/cinema/build_experimental_pack.py` (hook-conflict, mod-count, exclusivity and
   production-unchanged checks).
4. Android APK: **not built.** Standing instruction from earlier work was not to resume the Android installer; the
   `android/` folder was already untracked on `main` and was left untouched.
5–8. Research, test report, camera guide, this report (in `docs/`).
9. Commits on `cinema-update`: `f4cece2` HUD + framework, `1a15748` Pro 422 Advanced, `24683ed` shutter + LUT tools,
   `89027dc` experimental pack, plus the docs commit.

## Known issues / compatibility

- Pro 422 Advanced and Pro 422 Bitrate patch the same rows: never load both. The experimental pack contains only
  Advanced; the builder refuses to pack both. Either one accepts rows left patched by the other and restores stock.
- HUD's Pro 422 indicator reads only the 4K 24p, HD 24p and HD 120p rows; other per-mode choices are not shown.
- HUD status shows `FPS --`: the capture rate is not yet available, so no fps-dependent display.
- 6K 24p/30p ON blocks Pro 422 Advanced (ON and OFF both refuse until 6K is off), same as Pro 422 Bitrate.
- HD 60p v7h needs the power-switch cycle after first enabling it (logged as `p4a_cycle`).
- Pre-existing, not from this work: `src/movie_nr` test references a removed mod; `test_sd_boot_qemu.py` fails.

## Next steps

1. Owner runs the camera guide, sections 0–4 first (HUD), then 5–7 (Pro 422 Advanced).
2. Trace the capture-fps / format properties (candidates `ACT_IconFrameRate`, `ACT_HfrRecFramerate`) for the HUD.
3. Look for a supported shutter set command (model property `0x15b` writer) before any Auto Shutter Angle work.
4. LUT monitoring needs a display-only LUT stage on the LCD path; only then can the `.a7lut` container be used.
