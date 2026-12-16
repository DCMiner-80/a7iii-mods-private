# Cinema Update — Minimal Camera Test Plan (2026-12-13)

Only features with enough evidence are included. Two short sessions, one pack (`experimental/cinema_update/`,
`MLV2.TAR` `58350bc2…`, `libJit.so` `5f976dda…`). Production pack untouched; a battery pull (10 s) always returns the
camera to stock. The owner runs every step.

Excluded on purpose: auto shutter, LUT monitoring (no evidence-backed in-camera path), HUD numeric extras, PAL.

## Session 1 — HUD (read-only on the camera's state; draws on the OSD only)

**T1. Recording detection + red frame** — resolves U1, U3, U10.
- Settings: NTSC, XAVC S 4K 24p 100M, Movie dial, LCD. MODS: Cinema HUD ON, Rec Detect ON, frame Medium, blink OFF, Status Line On + mode.
  Pro 422 Advanced OFF.
- Steps: 1) leave in standby **5 min** (watch for freezes). 2) record 10 s ×5 (start/stop). 3) open MENU, Fn, playback once
  each while in standby. 4) DISP through all screens. 5) look in the EVF during one recording. 6) turn the HUD OFF.
- Also: switch Record Setting through 4K 24p / 4K 30p / HD 24p / HD 30p / HD 60p / HD 120p in standby; the status line
  must follow within ~1 s (`4K 24p 100M` …). Settings ids camera-confirmed by `research/tenbit/bkset_probe` (2026-12-16).
- Expected: `STBY` in standby; red frame + `REC 00:0x` only while recording; frame gone within ~0.3 s of stop; HUD hides
  behind menus; nothing left after OFF.
- Failure indicators: camera freeze / reboot (→ U1 fails: switch to the widget-hook design), frame stays after stop,
  HUD paints over menus.
- Logs: `--fetch-logs` → `cinema_hud.log` (`hud_rec`, `hud_busy`, `hud_plane`).
- Recovery: battery pull.

**T2. Guide placement** — resolves U2.
- HUD guides 2.39:1 + crosshair + thirds ON. Take one phone photo of the LCD square-on.
- Expected: 2.39 lines symmetric inside the image, crosshair at image centre. Failure: offset → adjust `CG_IMG_Y`.

## Session 2 — Pro 422 Advanced (encoder rows only; regression + 100M)

**T3. Per-mode options** — resolves U4, confirms per-mode independence and the cycle warning.
- Settings: NTSC, stock card UHS-II V60/V90, MODS: Pro 422 Advanced ON with 4K24 = 422 100M, 4K30 = Stock,
  HD30 = 422 100M, HD60 = 194M+v7h (default), others default.
- Steps: 1) power switch OFF 5 s → ON (v7h). 2) record 10 s each: 4K24, 4K30, HD30, HD60 (APS-C On).
  3) try to change an option while recording (should be deferred). 4) Pro 422 Advanced OFF, power switch OFF 5 s → ON,
  record 10 s HD60.
- Expected (ffprobe): 4K24 High 4:2:2 10-bit ≈ 100 Mb/s; 4K30 stock High 4:2:0 ≈ 100 Mb/s; HD30 High 4:2:2 ≤ 100;
  HD60 High 4:2:2 ~150–194 with oversampling; last HD60 stock. Log: `p4a_on`, `p4a_rec_deferred`, `p4a_cycle 1` then
  `p4a_cycle 0`.
- Failure: "Recording not possible" or 0-byte clips on a 100M mode (→ U4 fails: drop 100M), 4K30 not stock (→ independence
  broken, stop).
- Recovery: battery pull.

Total: ~25 minutes, about 12 short clips.
