# Status — current pack, open items

**This page is the one source of truth for "which pack is current".** The
README, `HANDOFF.md` and the PowerShell commands must not pin hashes; the
SHA-256 values live in `manifest.json`, `run_a7m3_ram_test.py`
(`PINNED_FILES`) and `experimental/cinema_update/BUILD_INFO.txt`, and
`build_custom_pack.py` / `tools/cinema/build_experimental_pack.py` write them.

Last updated: 2026-12-19 (after merge of `cc83a08`).

## Packs in this repo

| Pack | Location | `MLV2.TAR` | `libJit.so` | Contents |
|---|---|---|---|---|
| **Cinema Update — Stable** | `experimental/cinema_update/` | `c9dd80f0` (296,960 B) | `34e2c16b` | 10 mods: Pro 422 Advanced, Cinema HUD, **Face Track 120p**, Film Sims 3D, Recipe Lab, Arri Curves, Full Touch Menu, Remove NTSC/PAL Banner, 6K 24p/30p, Mods Tab Look |
| Previous stable | repo root | `128439d9` (286,720 B) | `9275ed72` | 9 mods: Pro 422 Bitrate instead of Pro 422 Advanced + Cinema HUD; no Face Track 120p; older Recipe Lab / Film Sims 3D |
| Older community test pack | `share/A7III-FW404-RecipeLab-FilmSims3D-RAM-Pack/` | `a8de140d` | `9883c617` | Recipe Lab + Film Sims 3D + Arri Curves + Full Touch Menu + Mods Tab Look |

The first 8 hex digits are shown; `manifest.json` has the full hash and the
byte size. Verify a pack before you load it:

```bash
sha256sum MLV2.TAR libJit.so    # compare with manifest.json
python3 run_a7m3_ram_test.py --check
```

The `share/` pack is a release folder. It holds binaries, licences and its own
README. Its source code is **not** copied there any more: `src/`, `pmca/` and
`run_a7m3_ram_test.py` in the repo root are the only copies.

## Build and test state

- `make env` shows which external inputs are present.
- `make build` rebuilds every `.mod`. `make test` runs `pytest`. `make pack`
  repacks the root `MLV2.TAR` and `libJit.so`. The Cinema Update pack is
  rebuilt by `tools/cinema/build_experimental_pack.py`.
- `pytest` covers the Recipe Lab and Film Sims 3D builds of the current pack
  (`recipe-lab-experimental`, `film-sims-3d-experimental`) and Face Track 120p
  when its inputs are present.
- CI runs `pytest` on every push and pull request.
- The current tests are **not** run against the mods in `components/`. Those
  mods belong to the frozen root pack (see `HANDOFF_20261218.md`), which ships
  older builds of Recipe Lab (9,248 B) and Film Sims 3D (158,596 B). The
  photo-view banner, the zero-thread rewrite and the `PRH1` GPU hub came later,
  so the current tests describe a different build. Rebuild both mods from the
  current source with `make build` and the tests pass — a local rebuild on
  2026-12-19 gave bytes identical to `components/experimental/`. Change the
  root pack only when it is meant to be re-released.
- The cases `pro-422-bitrate`, `sixk-2430` and `movie-nr` also read mods in
  `components/`. They skip here because the firmware dumps are missing. If they
  run, they test those frozen mods, not the current source.

## Known failures

1. **Film Sims 3D I5/I6 need a captured fixture.**
   `src/film_sims_3d/build_liro/prev_kit_2207c9f6.bin` is a RAM capture, and
   `build_liro/` is gitignored, so a fresh clone does not have it. The test
   prints `SKIP I5/I6` and runs the other checks.

## Safety note on the current Film Sims 3D fill rule

`region_is_free` now treats a word as free space when it is 0 or within
`FILL_HARD_BITS` (20) bits of `0xAAAAAAAA`. A word over 15 bits is refused only
when the word before it is also over 15 bits, and a 64-word chunk must average
at most 9 bits/word. So one isolated real data word (for example `0xA5A5A5A5`,
16 bits) is accepted as decay. Blocks of real data are still caught. Commit
`9bf27cf` documents this as deliberate (an 18-bit word was seen on a warm
camera). To tighten it, change `FILL_HARD_BITS` in
`src/film_sims_3d/film_sims_3d.c` and rebuild — do not change the test.

## Open engineering items

Causes and evidence are in `HANDOFF.md`. This is the short list.

| Item | Where | Note |
|---|---|---|
| 6K 24p/30p needs a manual OFF → 5 s → ON cycle | `src/sixk_2430/` | Film Sims 3D already re-hooks after a warm boot (`rehook_after_warmboot`); the same trick would remove the power cycle. |
| Film Sims 3D picks an RTOS window by guess | `src/film_sims_3d/`, HANDOFF §4.13–§4.16 | The fill check is an inference. More page maps across camera states (idle, live view, after REC, playback) would turn it into evidence. |
| MODS tab is not touch-enabled | `HANDOFF_MENU_TOUCH.md` | Full Touch Menu works in the stock tabs only. |
| Key hook and auto-lock are copied in Recipe Lab and Film Sims 3D | `src/recipe_lab/`, `src/film_sims_3d/` | The GPU `postRender` hub is shared in `src/cinema_common/cinema_pr_hub.h`; the `EventManager::push` hook, banner and auto-lock code are still two copies. |
| Android APK is only on Google Drive | README | Publish it as a GitHub Release with a SHA-256 so users can check the file. |
