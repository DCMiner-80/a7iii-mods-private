# Cinema Update — research findings

Target: ILCE-7M3, firmware 4.04, Mod Loader v2 (`core.bin` in `components/`).
Evidence levels used below: **static** (disassembly of the 4.04 binaries), **emulator** (Unicorn/QEMU),
**camera** (a run on the physical A7 III). Nothing here is camera-verified unless it says so.

Binaries used (all 4.04):
- `viewUnified2.so` sha256 `f561a1e5…` (the hash the loader pins), `libObj.so`, `libmpr.so`: extracted rootfs copy
  (`~/.gemini/antigravity/brain/9ae097a2-…/scratch/rootfs/`, not in this repo).
- `av-cam.bin` 4.04: `../emulator/a7m3_inputs/av-cam.bin` (research workspace, not in this repo).
- Upstream: `bionz-x-research` local clone at commit `d2eadce` (loader, packer, A7 III layout); `prism-research`
  (AlphaPrism, read 2026-12-11); `ZVE10-Plugin`, `Sony-PMCA-RE` local clones (not re-read this pass).

All addresses below are `viewUnified2.so` file/VA offsets unless marked. Thumb entry points have bit 0 set.

## 1. Recording state (needed by Red Frame, HUD, Pro 422 standby gate, Auto Shutter Angle)

**Static, high confidence.**

| Symbol | Offset | What it does |
|---|---|---|
| `WrapperSettingUtil::isMovieRecording(ViewBaseProduct*)` | `+0x2eddb3` | `r2 = 0x16, r3 = 3`, tail-calls `isInhOn` |
| `WrapperSettingUtil::isInhOn(ViewBaseProduct*, unsigned, unsigned)` | `+0x2edccd` | builds `ParamList {0x101: factor, 0x102: 200}`, calls `viewManagerIf::getModelInfo("@M096", 2, out, in)` (libObj `+0x134809`), requires `out[0x103] == 200`, then returns bit `(group & 31)` of word `group >> 5` of the `PrmNumberList out[0x104]` |

- `isInhOn` never reads `r0` (`this`) or `r1` (product): both are overwritten before use. A mod can therefore call
  `isMovieRecording(0, 0)`.
- **Failure behaviour:** if `getModelInfo` returns 0 or `0x103` is missing, `isInhOn` returns **1** (inhibited). For
  `isMovieRecording` a failed query therefore reads as "recording". The red frame fails visible, never hidden.
- Sony's own name for this query is "movie recording", and it is what the UI uses. It reflects the camera's state,
  not a REC key event, so it also covers REC started by the shutter button (if assigned), remote, or a recording
  that stops on its own (card full, error, temperature).
- **Unknown (needs camera):** whether `getModelInfo` is safe to call from a mod's own thread. It goes through
  `ViewManager::getModelInfo` (libObj `+0x8662e5`), which walks ViewManager tables without a lock visible at the
  top level. Recipe Lab's camera-verified model calls (`requestModelExecute`) all run on the UI thread. The HUD
  polls at 4 Hz from its keeper thread; the camera test guide starts with a standby-only soak to catch this.

Other candidates found, not used: `CmnViewBigModelUtil::checkRecordingMode` (`+0x3ba11d`),
`ACT_LabelMovieRecTime` (REC timer widget, `+0x4ff4cd`), libmpr `MprIfMcmd::ConPutRecState`.

Ruled out for now: "movie file open on the card". The project's SD reader parses FAT/exFAT from the raw
`/dev/mmca1` device, which suggests Linux does not mount the card, so an open-file check would see nothing.

## 2. Shutter speed (Auto Shutter Angle, HUD)

**Static.** `CmnFnWrapper::GetShutterspeedValue(ViewBaseProduct*)` (`+0x2d32b1`):
- `getModelSingleton()` (`+0x161951`, already used by Recipe Lab), then `model->vtable[+0x60](model, 0x15b, …)`
  returns a **numerator and denominator** (`num/den` seconds; `den == 0xffff` is a special case, likely BULB).
- The result is matched against a table of up to 59 float steps and returned as a step index.
- `GetShutterspeedRange` (`+0x2d3049`) gives the min/max index.

**Not found:** a verified way to **set** shutter speed. Recipe Lab sets Creative Style / WB / PE / DRO through
`requestModelExecute("@M00B", cmd, ParamList)` with known command numbers; no shutter command number is known.
Auto Shutter Angle is therefore display-only in this update (see §6).

## 3. Frame rate and format

**Static, partial.** Candidates: `ACT_IconFrameRate` (`+0x481b05`), `Check_ACT_FrameRatePb`, `ACT_HfrRecFramerate`
(S&Q), `CmnViewModelWrpCameraEeStatus::setCameraDispResolutionEEFrameRate…`. The model property numbers they read
are not traced yet. Until they are, the HUD shows frame rate / format as **unavailable** (`--`), never a guess.

## 4. OSD (all overlay features)

**Camera-verified (HANDOFF §4.32, §4.35):** in movie mode im.elf shows one 640×480 RGBA4444 plane mapped from
`/dev/mem` at PA `0xfe33a000` (pitch 1280 B). Recipe Lab / Film Sims 3D find it in `/proc/self/maps` and draw
through their **own** `/dev/mem` map, made once and never unmapped (a stale map can only draw into a hidden plane,
never fault). Sony repaints its own icons on the same plane; a keeper thread re-checks and redraws.

- Ownership: Sony owns the plane. Mods share it. Two mods drawing at the same time overwrite each other's pixels
  but cannot fault. The HUD draws only at the frame edges and thin guide lines, away from the RL/FS3D banner
  rows (y 38–65).
- Colour: RGBA4444 as `0xRGBA` per 16-bit pixel (Recipe Lab's banner uses `0xfc2f` border, `0x112c` fill).
- Recorded pixels: the OSD plane is composited for display only. Drawing on it cannot reach the recorded image.
- Photo mode uses two other planes through im.elf's own `/dev/stream` views; the HUD is movie-mode only.

## 5. Mod Loader v2 capabilities (for Pro 422 Advanced and the HUD settings)

**Static + upstream emulator.** `core.bin` (10,684 B, live pack) supports `SMOD_V2_FLAG_SUBMENU`: up to 8 option
rows × 6 choices (labels ≤ 23 chars, options ≤ 17). Selected indices are written to `bss + bss_cfg_off` before
`on()`, and a `cfg_call(reason=2)` runs when an option changes while the mod is ON. The upstream A7 III loader test
(`test_mlv2_ilce7m3_unicorn.py` §9) covers a submenu against the 4.04 menu code. **No submenu mod has run on this
camera yet.**

The core refuses two mods hooking the same address. The HUD uses **no hooks** (keeper thread only), so it can run
next to Recipe Lab and Film Sims 3D.

## 6. LUT monitoring

**Static, from existing work.** Film Sims 3D writes three things in av-cam (LIRO hook): `CC_Cap`, `CC_MonLV` and
`EC_DIR`. It is camera-verified that its looks are **baked into recorded video**. Whether `CC_MonLV` alone feeds only
the monitor in movie mode is **not established**: during movie recording the recorded and displayed images may
come from the same colour stage. Sony's own Gamma Display Assist is a display-only S-Log → 709 transform, so a
display-only path exists in silicon; where its curve lives in av-cam is not traced.

Conclusion for this update: no display-only LUT path is proven, so LUT monitoring is **not enabled** in any pack.
Delivered instead: the offline `.cube` validator/converter (`tools/lut/`).

## 7. Encoder (Pro 422 Advanced)

**Camera-verified base (docs/PRO_422_BITRATE.md):** per mode, 5 `.rodata` blocks (profile row, bitrate word,
two CPB codes, mode descriptor). Camera-verified caps: 4K 150 and 200 Mb/s, HD 194, 120p 200. The v7h oversampling
(168 more blocks) belongs to HD 59.94p only and needs a power-switch cycle.

Bitrate words are in units of 64 b/s. Stock CPB codes: 100M rows `07/06`, 50M rows `05/04`; the Pro 422 rows use
`08/06`. A 100 Mb/s cap with the stock 100M CPB codes matches a stock-proven row; any other combination is not
validated and is not offered.

## 8. Open questions for camera tests

1. Is calling `isMovieRecording` from the HUD keeper thread stable (standby soak, then recording)?
2. Does the frame track start/stop/card-full exactly (`hud_rec 1/0` log lines vs. what happened)?
3. Does Sony's repaint flicker the guides, and how fast does the keeper restore them?
4. Submenu on the A7 III: open, change options, Mod Status ON/OFF, Back.
