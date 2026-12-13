# Cinema Update — progress tracker

Branch: `cinema-update` (local, from `main` `c10f440`). Production pack untouched:
`MLV2.TAR` `128439d9…`, `libJit.so` `9275ed72…`, `manifest.json` `b6457641…` (copies in
`backup_pre_cinema_20261213/`). Experimental builds go to `experimental/cinema_update/`, never the pack root.

## Status

| # | Phase | State |
|---|---|---|
| 0 | Discovery | done — see `CINEMA_UPDATE_RESEARCH.md` |
| 1 | Shared framework `src/cinema_common/` | in progress |
| 2 | Recording Red Frame | pending (part of the HUD mod) |
| 3 | Pro 422 Advanced | pending |
| 4 | Cinema HUD | pending |
| 5 | Auto Shutter Angle | pending |
| 6 | LUT monitoring | pending |
| 7 | Tests | pending |
| 8 | Experimental pack | pending |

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
