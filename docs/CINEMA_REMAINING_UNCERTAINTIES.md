# Cinema Update — Remaining Uncertainties & Research Directions (2026-12-13)

| # | Question | Blocks | Cheapest way to resolve |
|---|---|---|---|
| U1 | Is `isMovieRecording` safe to call from a non-UI thread (HUD keeper, P4A config callback)? | Red frame, timer, standby gate | Camera T1 (5 min standby + 5 rec cycles, read `cinema_hud.log`). Fallback: hook a UI-thread REC widget's `UserSetProperty` |
| U2 | Does the 16:9 image sit at y 37, 640×405 on the plane, on LCD and EVF? | Guides placement | Camera T2: one phone photo of the LCD with 2.39 + crosshair on |
| U3 | Does the overlay-busy heuristic catch menus / Fn / playback? | HUD drawing over Sony UI | T1 step H4 |
| U4 | Does the encoder accept a 4:2:2 profile row with the stock 97 Mb/s rate and `07/05` CPB codes (100M options)? | 100M options | Camera T3: 10 s clips 4K24 100M and HD30 100M, ffprobe |
| U5 | Who owns the encoder-setup object whose `+0x7e0` holds the selected record (fps / size / class)? | HUD fps & format, shutter after fps change | Static: find callers of the lookup at `0x639f1e9e` and the object base; then a read-only RAM probe |
| U6 | Which chip receives display channel 8 (`{0xB0,0x35,idx}` monitor-LUT command)? Does it hold loadable tables? | Any custom monitoring LUT | Static: trace `0x63a56fdc` queue consumer / chan 8 handler; a6700 CP research in prism-research (`docs/a6700-cp`) for a comparable panel processor |
| U7 | Is there a live-view YUV buffer reachable from Linux, and what CPU budget does im.elf have? | Waveform, false colour, software LUT | Static: VDF display buffer descriptors; read-only probe |
| U8 | Does `SetNextFunctionValue(…, 0x15b)` step the shutter in **movie** M mode, and from which thread is it safe? | Auto shutter | Build a minimal step-only test mod (UI-thread hook, like Recipe Lab); camera test later |
| U9 | Numeric sources for battery %, temperature, remaining time, audio level, ISO, WB | HUD extras | Hook the corresponding `ACT_Icon*::UserSetProperty` setters (values arrive formatted on the UI thread) |
| U10 | EVF / HDMI-info planes: same plane as LCD or separate? | Red frame on EVF / HDMI | Look during T1 (EVF), HDMI later |
| U11 | Movie 50/60 Hz anti-flicker: any movie-side setting? | Shutter presets | Static: trace `SET_FLICKER_MODE[%d]` in av-cam |

## Round 2 status (2026-12-13)
- U5: **resolved for the HUD (2026-12-16).** `research/tenbit/bkset_probe` (read-only libbackup scan, camera run) found
  `0x01070c9a` = movie frame rate (0 60P, 2 30P, 3 24P, 4 120P), `0x01070c9c` = format (1 HD, 6 4K), `0x01070c9e` =
  bitrate class (0a 50M, 0e 100M). The HUD reads them ("Status Line: On + mode"). Still open: PAL values, S&Q capture
  rate, and whether Backup_read is safe from the HUD keeper thread (tested with T1).
- U6: narrowed. Receiver = VPH panel-output mailbox `0x8f013a`; payload is a preset register write to the display device. Custom tables need an unknown chip register map → blocked by rules for now.
- U8: API is movie-aware (`GetShutterspeedRange` checks `isMovieState`). Thread/test still open.
- U9: direct hooks found for WB, ISO, iris, shutter; battery/timer/audio/format have none.

Things that are **not** uncertain any more (settled in this audit): per-mode independence of the encoder rows (unique-key
table), level/CPB headroom, the v7h power-cycle in both directions, `isMovieRecording` argument use, monitor/movie sharing
of the CamCore 3D LUT, and that Sony's monitor LUT command carries only a preset index.
