# MODS — handoff & roadmap (2026-12-10)

**Start here.** This is the short entry point for anyone (human or agent) picking up MODS work. Full build and test history of every mod: [`HANDOFF.md`](HANDOFF.md) (§4.x). Menu Touch details: [`HANDOFF_MENU_TOUCH.md`](HANDOFF_MENU_TOUCH.md). Install/run steps: [`README.md`](README.md).

## 1. Current state

- **Target:** Sony A7 III (ILCE-7M3), firmware **4.04**, NTSC. RAM-only Mod Loader v2 (`MLV2`), MODS tab = MENU tab 7.
- **Live pack (2026-12-10):** `MLV2.TAR` `128439d9…` + `libJit.so` `9275ed72…` (= camera-verified `a97287ae` with two mods renamed: Menu Touch Full → **Full Touch Menu**, No NTSC/PAL Nag → **Remove NTSC/PAL Banner**; code unchanged; backup `backup_pre_reorder_20261210/`), 8 mods: v7h + **4K 24p/30p 200 Mb/s** + No NTSC/PAL Nag + **6K 24p/30p** (locked out against Pro 422), §4.45. Previous: `5cdcaeb3…` in `backup_pre_sixk_20261210/`. Backups: `backup_pre_4k200default_20261210/` (150 M + nag), `backup_pre_notvnag_20261210/` (v7h 6 mods). `HANDOFF.md` §4.44. NR mods tried and removed (§4.41–§4.43).
- **Previous camera-verified pack backup:** `backup_pre_nr_holygrail_20261210/` (`MLV2.TAR` `72cfa737…`, camera PASS 2026-12-10, `HANDOFF.md` §4.39).
- **Repo:** private `abetllacer/a7iii-mods-private`, branch `main`. This folder is the working copy.

| Mod | State | Notes |
|---|---|---|
| Recipe Lab | ✅ camera-verified | 77 recipes; photo + movie banner; Picture Effect guard |
| Film Sims 3D | ✅ camera-verified | 56 hardware 3D-LUT looks, baked into video/JPEG |
| Pro 422 Bitrate | ✅ camera-verified | 6 NTSC modes → High 4:2:2 10-bit (4K 200, HD 194, 120p 200 Mb/s) **+ `v7h` zero-seam `2×2` oversampled APS-C 1080p 59.94p** (198 blocks / 728 B, `p422_on 000000c6`). Requires 1× OFF 5 s → ON power-switch cycle after toggling ON for `v7h` I-cache reload. Spec: [`docs/PRO_422_BITRATE.md`](docs/PRO_422_BITRATE.md) |
| Arri Curves | included as-is | from bionz-x-research, not re-tested |
| Menu Touch Full | 🔶 partial | works in Sony tabs, **not inside the MODS tab** |
| Mods Tab Look | ✅ | always on |
| 6K 24p/30p | ✅ camera-verified (power-cycle after every ON; 6K OFF → Pro 422 ON works without a battery pull); works in S-Log3 (24p full width, 30p 1.18× crop, 60p, lockout OK); scrambles if 6K is switched ON again without a power cycle (rows must be reset by the power-on); always OFF 5 s → ON after any ON; Film Sims OK | v3 6K kit as a toggle; locked out against Pro 422; OFF 5 s → ON after ON; never 4K while ON (§4.45) |
| No NTSC/PAL Nag | ✅ camera-verified 2026-12-10 (caution gone after OFF→ON) | 4 B bx-lr patch in viewUnified2.so (im.elf RAM); cold-boot caution still shows |

## 2. Open issues (fix these before new features)

1. **Picture Effect from the camera menu + an active Film Sims 3D look** is not guarded (the RL-side guard is done). Needs a verified way to read the camera's PE setting from FS3D. Known crash class: PE recipes under a locked FS3D look (§4.36).
2. **Movie-mode overlays blink** (Cinema HUD, RL/FS3D movie banner): Sony redraws the plane in place. Handoff: [`HANDOFF_OSD_BLINK.md`](HANDOFF_OSD_BLINK.md).
2. **Menu Touch inside the MODS tab** doesn't work. Trace and status in `HANDOFF_MENU_TOUCH.md`.
3. **Pro 422 clip C0009** (2026-12-08) recorded stock 8-bit with only `p422_on` in the log. Cause unknown; not reproduced since.
4. Pro 422 not tested: long takes, heat, card stalls at 200 Mb/s, audio sync.

## 3. Roadmap (ranked, realistic)

### Tier 1 — proven method, mostly packaging
| Idea | Plan | Builds on |
|---|---|---|
| **Pro 422 for PAL** (25p/50p/100p) | Find the PAL rows next to the NTSC ones in the XAVC S encoder table (`0x63e34xxx` / `0x63e38xxx`), add blocks to `src/pro_422_bitrate/`, extend Unicorn tests | Pro 422 (`.rodata` only, live toggle) |
| **Custom LUT loader** (`.cube` from SD) | Host converter `.cube` → `.zplook`; FS3D reads a file from the card into a look slot | Film Sims 3D LUT injection |
| Close open issues 1–2 | see §2 | — |

### Tier 2 — camera-proven research kits → mods
| Idea | Kit (research workspace / public repo) | Catch |
|---|---|---|
| **6K-oversampled HD 24p** (+45–60 % detail, ~100 Mb/s, normal HD file) | `research/tenbit/hd_6k_native_*`; public `research/hd_6k_native_24p/` | Patches RTOS **code** → needs power switch OFF 5 s → ON after arming (I-cache reload). Pro 422 showed the MODS tab and RAM patches survive that switch cycle, so an "arm, then OFF/ON" mod is plausible — design and test it |
| **Uncompressed 4:2:2 buffer** (`hd_comp0`) | `research/tenbit/hd_comp0_test/`, `hd_60p_comp0_test/` | Same OFF/ON catch |
| 1.2× crop 30p, 60p 150M, 120p comp0 | `research/tenbit/` (e.g. `hd_120p_comp0_test/`) — kept private, not in the public repo | Same OFF/ON catch; check each kit's README for its camera result |

Port rule: reuse the kit's exact blocks + stock-byte checks; **never** add the `rc_aic` / `Sequence_Movie` blocks (`0x635d6106`, `0x63957d66`, `0x63957fe2`) to a 1080p mod.

### Tier 3 — possible, real engineering
- Frame guides / 2.39 lines / anamorphic desqueeze preview (OSD drawing already works: photo views + movie plane PA `0xfe33a000`, RGBA4444 640×480).
- False colour / exposure aid (needs fast live-frame reads; performance unknown).
- Intervalometer (button-event injection like Recipe Lab's controls).

### Not realistic (ruled out by research)
True >8-bit sensor/ISP output; 4K 50/60p (encoder at its limit); oversampled 60p (paused, hardware-register fault); RAW video; auto-start at power-on (breaks "battery pull = stock").

## 4. How to work on a mod

1. **Back up first:** copy the changed files to `backup_pre_<topic>_<date>/` (local only) — git history also keeps every committed version.
2. Edit `src/<mod>/`, run its build (`build_<mod>.py`) and Unicorn tests (`test_*_unicorn.py`, needs your own `av-cam.bin` 4.04).
3. Optional: QEMU check (MODS tab ON/OFF) with the emulator in the research workspace (`emulator/`, not in this repo).
4. `python3 build_custom_pack.py` → new `MLV2.TAR`, `libJit.so`, `manifest.json`, launcher pins. Run `test_run_a7m3_ram_test.py` and `run_a7m3_ram_test.py --check`.
5. Camera test (the user runs `sudo` and every camera step): `--run`, test in MODS, `--fetch-logs` before power-off, battery pull.
6. Record in `HANDOFF.md` (new §4.x: change, pack hashes, Unicorn/QEMU/camera result, log folder), update this file's tables, commit, push.

## 5. Rules (do not break)

- **RAM-only.** Never flash; never touch `/setting`, `/etc/ld.so.preload`, `Backup.bin`, `/system`, `/usr`.
- `G+0x3c` (`0x6433ccac`) is read-only (refuse unless `00`); never write `0x635d6106`, `0x63957d66`, `0x63957fe2`.
- Every write: exact stock-byte check before, read-back after, roll back everything on any failure.
- Recipe Lab and Film Sims 3D share the `EventManager::push` hook (`0x06B23F88`); `core.bin` refuses overlapping hooks — new mods must not reuse an occupied hook address.
- Only unmount disks named "Sony DSC Media". Don't install packages without asking.
- Never commit clips (`*.MP4`/`*.XML`), firmware, `camera_logs/`, `.venv`. Keep this repo private and never copy it into the public research repo.
