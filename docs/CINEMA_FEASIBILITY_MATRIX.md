# Cinema Update — Feasibility Matrix (2026-12-13)

Evidence: S static, Src source/upstream, E emulator, P physical (already on record). Details:
[CINEMA_FIRMWARE_FEASIBILITY_AUDIT.md](CINEMA_FIRMWARE_FEASIBILITY_AUDIT.md).

| Feature | Feasibility | Confidence | Evidence | Status | Camera test now? |
|---|---|---|---|---|---|
| **Red frame** — recording detection | POSSIBLE | Medium | S, Src | implemented | Yes (T1) |
| Red frame — persistent frame | POSSIBLE | Medium | P, S, E | implemented | Yes (T1) |
| Red frame — thickness | VERY POSSIBLE | High | E | implemented | with T1 |
| Red frame — blink | VERY POSSIBLE | High | E | implemented | with T1 |
| Red frame — LCD | POSSIBLE | Medium | P | implemented | Yes |
| Red frame — EVF | POSSIBLE | Low | S | unknown | look only during T1 |
| Red frame — HDMI info | POSSIBLE | Low | — | unknown | No |
| Red frame — HDMI clean | NOT POSSIBLE | High | design | — | No |
| Red frame — guaranteed cleanup | POSSIBLE | Medium | E | implemented | with T1 |
| **Pro 422 Adv** — per-mode independence | VERY POSSIBLE | High | S, E | implemented | Yes (T3) |
| 4K 24/30 200 | VERY POSSIBLE | High | P | implemented | regression only |
| 4K 24/30 150 | VERY POSSIBLE | High | P | implemented | optional |
| 4K 24/30 100 | POSSIBLE | Medium | S | implemented | Yes (T3) |
| HD 24/30 194 | VERY POSSIBLE | High | P | implemented | regression only |
| HD 24/30 100 | POSSIBLE | Medium | S | implemented | Yes (T3) |
| HD 60 194 / 194+v7h | VERY POSSIBLE | High | P | implemented | regression only |
| HD 60 100 | POSSIBLE | Medium | S | implemented | optional |
| HD 120 200 | VERY POSSIBLE | High | P | implemented | regression only |
| HD 120 100 | POSSIBLE | Medium | S | implemented | optional |
| PAL modes | POSSIBLE | Medium | S | not implemented | No (NTSC-only work) |
| S&Q 4:2:2 | POSSIBLE | Low | S | not implemented (stays stock) | No |
| Power-cycle handling | VERY POSSIBLE | High | P, E | fixed this audit | with T3 |
| 6K exclusivity | VERY POSSIBLE | High | E | implemented | No |
| Standby-only config | POSSIBLE | Medium | S | implemented | with T3 |
| True 10-bit sensor data | NOT POSSIBLE | High | S (ISP 8-bit) | — | No |
| **HUD** — timer | POSSIBLE | Medium | S | implemented | with T1 |
| HUD — standby | POSSIBLE | Medium | S | implemented | with T1 |
| HUD — actual FPS | VERY POSSIBLE | Medium | S, E, P (ids) | implemented: Record Setting fps from settings id `0x01070c9a` (camera-confirmed 2026-12-16, NTSC); display not camera-tested | with T1 |
| HUD — format | VERY POSSIBLE | Medium | S, E, P (ids) | implemented: settings ids `0x01070c9c` (format) + `0x01070c9e` (bitrate class), camera-confirmed 2026-12-16; keeper-thread read tested with T1 | with T1 |
| HUD — mod indicators | VERY POSSIBLE | High | E | implemented | with T1 |
| HUD — bitrate cap | VERY POSSIBLE | High | S, E | implemented: all 6 modes, the current mode's cap when "On + mode" knows the mode | with T1 |
| HUD — remaining time | POSSIBLE | Low | S | no | No |
| HUD — battery % | POSSIBLE | Low | S | no | No |
| HUD — temperature | POSSIBLE | Low | S | no | No |
| HUD — ISO | POSSIBLE | Medium | S (`ACT_ISOSensitivity` setter) | no | No |
| HUD — aperture | POSSIBLE | Medium | S | no | No |
| HUD — shutter / angle | POSSIBLE | Medium | S | no | No |
| HUD — white balance | POSSIBLE | Medium | S (`ACT_IconWbMode` setter) | no | No |
| HUD — audio meters | POSSIBLE | Low | S | no | No |
| HUD — power-cycle warning | POSSIBLE | Medium | S | log only | No |
| HUD — guides (2.39, 2.35, 4:3, 1:1, 4:5, 9:16, thirds, cross) | VERY POSSIBLE | Medium | E | implemented | Yes (T2, one photo) |
| HUD — waveform | POSSIBLE | Low | — | no | No |
| HUD — false colour | POSSIBLE | Low | — | no | No |
| HUD — many elements at once | POSSIBLE | Medium | E | implemented | with T1 |
| **Shutter** — nearest stock, automatic | POSSIBLE | Medium | S, P (interface) | not implemented | No (needs build) |
| Shutter — exact angle | NOT POSSIBLE | Medium | S + rules | — | No |
| Shutter — presets (nearest stock) | POSSIBLE | Medium | S, E (maths) | calculator only | No |
| Shutter — effective angle report | POSSIBLE | Medium | S | calculator only | No |
| Shutter — after fps change | POSSIBLE | Low | S | no | No |
| Shutter — S&Q | POSSIBLE | Low | S | no | No |
| Shutter — manual override / disable | VERY POSSIBLE | High | design | — | No |
| Shutter — 50 / 60 Hz anti-flicker | POSSIBLE | Low | S | no | No |
| **LUT** — Sony Gamma Display Assist (Rec.709-style) | VERY POSSIBLE | High | S (native) | Sony menu | No (stock feature) |
| LUT — custom 1D | POSSIBLE | Low | S | no | No |
| LUT — custom 3D, display path | POSSIBLE | Low | S | no | No |
| LUT — custom 3D via CamCore, monitor only | NOT POSSIBLE | High | S, Src, P | — | No |
| LUT — `.cube` conversion | VERY POSSIBLE | High | E | tool done | No |
| LUT — import / slots / intensity | POSSIBLE | Low | S | no | No |
| LUT — LCD-only / EVF (preset level) | POSSIBLE | Medium | S, Src (a6700 E9868) | no | No |
| LUT — custom tables on LCD / EVF / HDMI | POSSIBLE | Low | S (preset register only) | no | No |
| LUT — S-Log3 recording preserved | VERY POSSIBLE (Sony assist) / POSSIBLE Low (custom) | | S | — | No |
