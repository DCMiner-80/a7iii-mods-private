# Cinema Update — progress tracker

Branch: `cinema-update` (local, from `main` `c10f440`). Production pack untouched:
`MLV2.TAR` `128439d9…`, `libJit.so` `9275ed72…`, `manifest.json` `b6457641…` (copies in
`backup_pre_cinema_20261213/`). Experimental builds go to `experimental/cinema_update/`, never the pack root.

## Status

| # | Phase | State |
|---|---|---|
| 0 | Discovery | done — see `CINEMA_UPDATE_RESEARCH.md` |
| 1 | Shared framework `src/cinema_common/` | done (`f4cece2`) |
| 2 | Recording Red Frame | done in Cinema HUD — ready for camera testing |
| 3 | Pro 422 Advanced | done (`1a15748`) — ready for camera testing |
| 4 | Cinema HUD | done, partial (fps/format/extras unavailable) |
| 5 | Auto Shutter Angle | blocked (no set API); calculator done (`24683ed`) |
| 6 | LUT monitoring | research only; offline tools done (`24683ed`) |
| 7 | Tests | done — `CINEMA_UPDATE_TEST_REPORT.md` |
| 8 | Experimental pack | done (`89027dc`), `experimental/cinema_update/`; no APK |

## Tools found (Phase 0)

- RE venv `../research/tools/re_venv` (python 3, `ziglang`, `unicorn`, `capstone`, `pyelftools`): builds and Unicorn tests.
- Loader + packer: `bionz-x-research` clone `d2eadce` (`tools/research/pack_mod_v2.py`, `tools/native_camera/mlv2/`).
- 4.04 binaries: `av-cam.bin` (research workspace), `viewUnified2.so` / `libObj.so` / `libmpr.so` (extracted rootfs).
- QEMU A7 III emulator: `../emulator/` (MODS tab ON/OFF checks; stubbed sensor/ISP/encoder).
- Android: SDK in `~/Library/Android/sdk`, Gradle, OpenJDK 17; installer project `android/` (untracked on `main`).
- Missing: no Ghidra project for 4.04 in the workspace (capstone scripts used instead).

## Decisions

- One **Cinema HUD** mod carries the red frame and the guides (one keeper thread, one set of OSD maps, no hooks).
- Recording state = Sony's `isMovieRecording` query (research §1). A failed query reads as recording.
- Shutter can be read but not set (research §2): Auto Shutter Angle ships as a display/calculator only.
- LUT monitoring not enabled: no proven display-only path (research §6).

## Checkpoint log

- 2026-12-13: Phase 0 complete; branch created; production pack backed up.
- 2026-12-13: Phases 1–8 complete offline. Next: owner camera run per `CINEMA_UPDATE_CAMERA_TEST_GUIDE.md`.
  Resume point for another session: `CINEMA_UPDATE_FINAL_REPORT.md` → "Next steps".
