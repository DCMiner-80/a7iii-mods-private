# Cinema Update — Firmware Feasibility Audit (ILCE-7M3 FW 4.04)

Date: 2026-12-13. Branch `cinema-update`. Evidence types: **S** = static (disassembly of the 4.04 binaries),
**Src** = source / upstream, **E** = Unicorn emulation, **P** = physical camera result already on record.
Nothing in this audit ran on the camera. Addresses: `av-cam.bin` VAs (base `0x635c6000`); `.so` offsets are file VAs.
Labels: VERY POSSIBLE / POSSIBLE / NOT POSSIBLE, as defined in the audit brief. The one-line summary per item is in
[CINEMA_FEASIBILITY_MATRIX.md](CINEMA_FEASIBILITY_MATRIX.md).

---

## 1. Recording Red Frame

### Discover / trace
- `WrapperSettingUtil::isMovieRecording(ViewBaseProduct*)` — viewUnified2 `0x2eddb3`. Body (16 bytes, fingerprinted by
  both mods): `push {r7,lr}; movs r2,#0x16; movs r3,#3; pop; b.w isInhOn@plt` → asks the inhibit model for inhibit id
  `0x16`, state 3.
- `WrapperSettingUtil::isInhOn` (viewUnified2 `0x2edc19`) builds a `ParamList` on its own stack, overwrites r0/r1 before any
  use (`movs r1,#0; add r0,r7,#0x14`), keeps only r2 (`mov r4,r2`) → **the `this`/product arguments are never read**; calling
  with `(0, 0)` is valid (S). ZVE10-Plugin (`src/zvp_native_bridge.c` `movie_is_recording()`, commit `07512df60e`) makes the
  same call with a NULL product (Src, other camera).
- The query goes `viewManagerIf::getModelInfo` (libObj `0x134809`) → `ViewManager::getModelInfo` (`0x8662e5`) → `0x86af80`
  (entry lookup, id range from `0x10001`) → `0x862baa` = virtual call `obj[0x1c]->vtable[0x2c]` on the model object
  (`@M096` modelInhWrapper). In-process dispatch, no IPC proven (S).
- Other recording sources exist but are deeper: libmpr `MprIfMcmd::ConPutRecState(FeaCore::RecState, MonCtrl*)` `0x86c549`,
  model `@M00D` modelMovieRec (`ModelMovieRecToInstance` libObj `0x62be1d`). Sony's REC indicator widgets:
  `ACT_IconMediaMovieRec`, `ACT_IconBattery_Rec` (act_icons.txt).
- Card-full / failure: `WrapperSettingUtil::isMemoryCardFull(int)` `0x2f003d`, `isCardLocked` `0x2f0009`,
  `isStillWriting` `0x2eed47`. When the recorder stops for any reason (card full, thermal, error) the inhibit state
  `0x16` is what the UI itself uses, so the same query follows it — not traced into each stop path (S, inference).

### Challenge
- **Thread:** the HUD calls the query from its own keeper thread (4 Hz). The model objects are owned by the UI thread;
  no lock was found around `ViewManager::getModelInfo`. A read-only virtual getter is usually safe, but this is the
  single biggest unknown (could race with model teardown on mode change). Not provable statically.
- **Overlay:** the movie OSD plane (640×480 RGBA4444, PA ≥ `0xfe000000`) is camera-verified as writable (P, HANDOFF
  §4.32) but Sony repaints it; the HUD redraws every 50 ms. Expect occasional flicker where Sony repaints the edges.
- **Displays:** the plane found is the one im.elf maps in movie mode. Sony has separate EVF layouts
  (`ACT_IconCautionTemp_EVF`, `ACT_FinderFrameRate`); whether EVF and HDMI info output show the same plane is unknown.
  HDMI "clean" output by definition hides the OSD, so a red frame would not appear there.
- **Cleanup:** OFF erases exactly what was drawn, but only on the plane still mapped; a plane switch while drawing
  leaves Sony to repaint (Sony overwrites anyway). "Guaranteed" cleanup cannot be claimed.

### Verdicts
| Sub-feature | Label | Conf. | Evidence |
|---|---|---|---|
| Actual recording-state detection | POSSIBLE | Medium | S (args unused, model dispatch), Src (ZVE10). Thread safety open |
| Persistent red frame | POSSIBLE | Medium | P (plane writable), S. Sony repaint → redraw loop |
| Configurable thickness | VERY POSSIBLE | High | E (23 HUD tests), pure drawing |
| Blinking | VERY POSSIBLE | High | E |
| LCD | POSSIBLE | Medium | P (plane is the LCD movie plane) |
| EVF | POSSIBLE | Low | separate EVF layouts exist; plane sharing unknown |
| HDMI info display | POSSIBLE | Low | not traced |
| HDMI clean output | NOT POSSIBLE | High | clean output carries no OSD by design; drawing into it would mean writing video pixels |
| Guaranteed overlay cleanup | POSSIBLE | Medium | erase-on-off implemented; plane switches handled by Sony repaint |

---

## 2. Pro 422 Advanced

### Discover / trace (new this audit)
- **The encoder mode table** is `0x63e34054`: **148 records × 100 B**, terminated by key `0x16`. Each record = key
  (`+0x00` group, `+0x04/+0x06` W×H, `+0x08` S&Q capture rate or −1, `+0x0c` frame code, `+0x10` interlace,
  `+0x14` bitrate class) followed by the profile row at `+0x25`, bitrate word at `+0x38`, CPB codes at `+0x3c/+0x44`.
- **Lookup:** `0x639f1eb6..0x639f1fcc` loops over the records and compares every key field with the requested mode
  (`[obj+0x6f8]` group, `+0x6ec/+0x6ee` size, `+0x704` frame code, `+0x700` interlace, `+0x718` class, `+0x6fc` S&Q
  rate); the match is stored at `[obj+0x7e0]` (`mla r3, 0x64, idx, table`). **Exactly one record per mode** (S).
- The six patched modes are records 4 (4K 24p 100M), 0 (4K 30p 100M), 14 (HD 24p 50M), 12 (HD 30p 50M), 10 (HD 60p 50M),
  6 (HD 120p 100M). Their neighbours are different modes: 4K 25p (rec 1), 4K 60M classes (2, 3, 5), HD 100p (7),
  HD 50p (11), HD 25p (13), **S&Q** (records 19–30, capture-rate field 30/50/60/100/120), 720p, proxy-size groups
  (`w0 = 0x11/0x14`). None of them share bytes with the patched rows → **per-mode independence is proven** (S).
- Frame codes: 0 = 59.94, 1 = 50, 2 = 29.97, 3 = 25, 5 = 23.976, 6 = 119.88, 8 = 100.
- Levels: 4K and HD120 rows `0x33` (5.1), HD 24/30 `0x29` (4.1), HD 60 `0x2a` (4.2). High 4:2:2 MaxBR = 4 × level base
  (4.1/4.2: 200 Mb/s; 5.1: 960 Mb/s) → 100/150/194/200 all inside the level (S + H.264 Annex A).
- Rate codes: 100M option = stock 97 Mb/s word `0x172068` with stock CPB codes `07/05`; 150M `0x23c346` `08/06`;
  194M `0x2e40d1` `08/06`; 200M `0x2faf08` `08/06`.
- **Power cycle:** row/rate changes take effect live (P, production doc). **v7h** includes 2 RTOS `.text` patches
  (`0x63d42274`, `0x63934dde`, HANDOFF line ~770) → needs power switch OFF 5 s → ON **both when turning on and off** (P).
- 6K lockout: `Sixk2430` signature at `0x63957624` read-only; ON refused (−8) if non-stock (E, 17+1 tests).
- 10-bit: the encoder writes 10-bit codes (P: 730–959 Y levels), but `McAvcYcData+0x36 = 0`: the ISP feeds 8-bit
  (AGENTS §4). True >8-bit sensor/ISP data is not provided by this mod.

### Challenge
- 100M options were never recorded. They reuse the stock 97 Mb/s rate/CPB words with the 4:2:2 profile row — the same
  combination already exists in no stock row, so encoder acceptance is likely but unproven.
- `p4a_cfg` runs in the core's config callback; it refuses while `isMovieRecording` says recording, but relies on the same
  thread question as §1. If the query is unavailable it fails closed (treats as recording → no change).
- Found and fixed: the power-cycle warning was logged only for v7h off→on (see code audit).

### Verdicts
| Sub-feature | Label | Conf. | Evidence |
|---|---|---|---|
| Independent per-mode activation | VERY POSSIBLE | High | S (unique-key lookup), E |
| Stock restoration per mode | VERY POSSIBLE | High | E (variant 0 = firmware bytes), P (OFF = stock) |
| 4K 24p / 30p 200 | VERY POSSIBLE | High | P (C0037–C0040) |
| 4K 24p / 30p 150 | VERY POSSIBLE | High | P (old default) |
| 4K 24p / 30p 100 | POSSIBLE | Medium | S, never recorded |
| HD 24p / 30p 194 | VERY POSSIBLE | High | P (2026-12-08) |
| HD 24p / 30p 100 | POSSIBLE | Medium | S |
| HD 60p 194 / 194+v7h | VERY POSSIBLE | High | P |
| HD 60p 100 | POSSIBLE | Medium | S |
| HD 120p 200 | VERY POSSIBLE | High | P |
| HD 120p 100 | POSSIBLE | Medium | S |
| CPB / level consistency | VERY POSSIBLE | High | S |
| PAL equivalents (4K25, HD25/50/100) | POSSIBLE | Medium | S: separate records exist; not implemented |
| S&Q 4:2:2 | POSSIBLE | Low | S: separate records 19–30, untouched (S&Q stays stock) |
| Shared configurable patch engine | VERY POSSIBLE | High | implemented (198 blocks, variants), E |
| Standby-only changes | POSSIBLE | Medium | depends on §1 query |
| Power-cycle handling | VERY POSSIBLE | High | rows live (P); v7h cycle both ways (P), now logged |
| 6K exclusivity | VERY POSSIBLE | High | E |
| True 10-bit sensor/ISP information | NOT POSSIBLE | High | 8-bit ISP input (`McAvcYcData+0x36 = 0`) |

---

## 3. Cinema HUD

### Data sources found
| Value | Source found | Read path | Notes |
|---|---|---|---|
| Recording / standby | `isMovieRecording` | viewUnified2 `0x2eddb3` | §1 |
| Timer | derived from the state edges | — | 250 ms granularity; not Sony's counter |
| Capture fps / format | encoder record pointer `[obj+0x7e0]` (frame code, size, class) | RTOS object, owner not located | also Sony widgets `ACT_IconFrameRate`, `ACT_IconMovieFormat`, `ACT_IconMovieRecQuality` (`UserSetProperty`) |
| Shutter | `CmnFnWrapper::GetShutterspeedValue` `0x2d32b1` → `model->vtable[0x60](0x15b, …)` num/den; `CmnViewModelWrpCameraShutter::getShutterSpeed` `0x2e603d` | UI thread | confirmed read API |
| Aperture | function id `0x15c` (same vtable path) | UI thread | id meaning inferred from adjacency |
| ISO | `WrapperIso` (set cmds `0x3f/0x39`), widget `ACT_IconIso*` | not traced to a getter | |
| White balance | widget `ACT_IconWbMode` | not traced | |
| Battery % | `ACT_IconBattery`, `BatteryLevel_C`, model `@M007` modelPower | not traced | |
| Remaining time | model `@M07F` modelRecRemainInfo (`ModelRecRemainInfoToInstance` `0x679a21`) | not traced | |
| Audio levels | model `@M09A` modelAudioLevelMeter (`0x41e591`) | not traced | |
| Temperature | only `ACT_IconCautionTemp` / `_EVF` (warning icon) | no numeric value found | |
| Media slot / crop | `ACT_IconRecordMedia`, `ACT_IconMediaDoubleSlot`, `ACT_IconAPSCSize` | not traced | |
| Picture Profile | Recipe Lab path (cmd ids on `@M00B`) | P for set; get not traced | |
| Live-view pixels (waveform) | not located | — | the OSD plane holds no image |

The safest integration for most values is to hook Sony's own widget setters (`UserSetProperty(int)` on the `ACT_Icon*`
classes, e.g. shutter `0x4b94cd`) — they run on the UI thread with already-formatted values. Not implemented.

### Verdicts
| Element | Label | Conf. |
|---|---|---|
| Red frame | see §1 | |
| Recording timer | POSSIBLE | Medium |
| Standby indicator | POSSIBLE | Medium |
| Actual FPS | POSSIBLE | Medium (record table proven, runtime owner missing) |
| Recording format | POSSIBLE | Medium |
| Active mod indicators | VERY POSSIBLE | High (reads its own patched bytes / FS3D shm) |
| Bitrate cap | VERY POSSIBLE | High (row word read directly) |
| Remaining recording time | POSSIBLE | Low |
| Battery % | POSSIBLE | Low |
| Temperature (numeric) | POSSIBLE | Low (no numeric source found; warning icon only) |
| ISO | POSSIBLE | Low |
| Aperture | POSSIBLE | Medium |
| Shutter / shutter angle | POSSIBLE | Medium |
| White balance | POSSIBLE | Low |
| Audio meters | POSSIBLE | Low |
| Power-cycle warning | POSSIBLE | Medium (patch state readable; whether the cycle happened is not observable) |
| Guides 2.39, 2.35, 4:3, 1:1, 4:5, 9:16, thirds, crosshair | VERY POSSIBLE | Medium (drawing proven in E; placement assumes 16:9 image = 640×405 at y 37, needs one photo) |
| Waveform | POSSIBLE | Low (no live-view buffer located; bandwidth/CPU unknown) |
| False colour | POSSIBLE | Low (same) |
| Many elements at once | POSSIBLE | Medium (full redraw every 50 ms on an uncached map; cost bounded but unmeasured) |

---

## 4. Auto Shutter Angle

### Discover / trace
- **Set path found:** `CmnFnWrapper::SetNextFunctionValue(ViewBaseProduct*, int)` (~`0x2d373c`) → `getModelSingleton()`
  (`0x161951`) → table branch on (arg − 0x12) → `model->vtable[0x44](model, 0x15b, 1)`; `SetPreviousFunctionValue`
  (`0x2d36dc`) sends 0. This is a **one-notch step** of the stock shutter list, through the same `vtable[0x44]` interface
  Recipe Lab already uses on camera (DRO id `0x27`) (S + P for the interface).
- **Read path:** `GetShutterspeedValue` `0x2d32b1` (`vtable[0x60](0x15b)` → num/den, den `0xffff` special) (S).
- No `requestModelExecute` caller carries key `0x15b`; the only custom-shutter command found (`cmd 0x1a`, key `0x235`)
  is a boolean flag, not a duration (S, req_exec_callers.txt).
- No API taking an arbitrary exposure time was found on the Linux side; exposure duration below the menu list would mean
  writing sensor integration registers in av-cam, which the project rules forbid.
- Anti-flicker: `MSGID_SET_FLICKERLESS_MODE_CMD`, `PARAMID_FLICKERLESS_MODE`, `CamUser::SequenceSetFlickerlessMode`
  (libObj), menu `MDT_7094_00_FLICKERLESS_SHOOTING` — a **stills** anti-flicker shoot setting; av-cam `SET_FLICKER_MODE[%d]`.
  No movie 50/60 Hz shutter preset found.
- Capture vs playback rate: the encoder table carries a separate S&Q capture field (`+0x08`), so the firmware distinguishes
  them (S); the runtime value is not yet readable (§3 fps).

### Verdicts
| Sub-feature | Label | Conf. |
|---|---|---|
| Nearest stock shutter, automatic (step + read until nearest) | POSSIBLE | Medium |
| Exact shutter angle | NOT POSSIBLE (under current rules) | Medium — no native fine-exposure API; sensor timing writes forbidden. A hardware limit is not proven |
| Each preset 45/90/144/172.8/180/216/270/360 (nearest stock) | POSSIBLE | Medium (maths VERY POSSIBLE: offline calculator, 6 tests) |
| Effective angle reporting | POSSIBLE | Medium (needs fps source) |
| Re-adjust after FPS change | POSSIBLE | Low |
| S&Q support | POSSIBLE | Low |
| Manual override / disable | VERY POSSIBLE | High (stop stepping) |
| No change while recording | POSSIBLE | Medium (§1 query) |
| 50 Hz / 60 Hz anti-flicker presets | POSSIBLE | Low (only the stills flickerless feature found) |

---

## 5. Custom LUT Monitoring

### Recording path (CamCore colour)
- av-cam strings `LutMode Change SA / CAP / MOV/MON` at `0x63ae8f72/78/7e`: the LUT mode is selected for **three**
  contexts, and **movie and monitor share one** (`MOV/MON`). The 3D LUT builder (`Create3DLUT`, `0x63ae93b6`) and the
  writer (`CamCore 3D-Lut table Write`, `0x63bf33bc`) serve that shared context (S).
- a6400 evidence E0505 (same function family) shows the table is a **5×9×9 YCbCr delta LUT**, ping-pong SRAM banks per
  `MOV/MON`, `Level 1..7` scaling (Src). Film Sims 3D changing recorded colour on the A7 III is the physical proof that
  this stage feeds the encoder (P).
- `IsSplit Change` (`0x63ae8fba`) shows an optional split of the CamCore path, but the log path `LUT Change : IsSplit
  Change 1->2` rebuilds the same shared LUT; no separate monitor-only bank was found (S).

### Display path
- `VDF::VdfDisplayCmdSetMonitorLut` (typeinfo `0x646e6214`, vtable `0x646b3494`): method `0x63ca7e98` takes **one byte**
  from the command and stores it via accessor `vtable+0xc38` (S).
- `VdfDisplayCmdSetPanelOut::VphSetMonitorLutCall` `0x63724aa4`: reads it back (`vtable+0xc34`), maps 1..4 → 1..4 else 0,
  calls `0x637298b0` → `0x63a53180`, which sends the 3-byte message `{0xB0, 0x35, idx}` on channel 8 through the generic
  poster `0x63a56fdc` (S). The receiver of channel 8 (panel/EVF controller or HDMI transmitter) is not identified.
- Linux: `CmnViewModelWrpUpdateDisplay::UpdateDisplayMonitorLut`, `isMonitorLutRequestNeeded`,
  `getMonitorLutFromMetaDataOrBkp`, `OBJRENDERER::SequenceAppSetMonitorLutCmd`, `CmnViewProcessDataElementCustomSLogDispAssist`,
  menu `MDT_7083_00_SLOG_DISP_ASSIST` — Sony's **Gamma Display Assist** chooses among ≤ 4 built-in display presets (S).
- No hardware LUT upload, display matrix or display 3D table writer was found on the panel-out path. A display LUT may
  exist inside the receiving chip with only presets exposed — unproven either way.

### Approaches
| Approach | Finding | Label |
|---|---|---|
| A. Extend Gamma Display Assist | preset index only (1..4); table contents not located (may live in the panel chip) | POSSIBLE, Low |
| B. Independent hardware display LUT | none found on the A7 III side | POSSIBLE, Low |
| C. Display-only matrix + gamma | none found | POSSIBLE, Low |
| D. Software processing of live-view pixels | live-view buffer not located; CPU/bandwidth on im.elf side unknown | POSSIBLE, Low |
| E. Reuse CamCore 3D LUT (Film Sims 3D path) | shared `MOV/MON` → changes recordings | NOT POSSIBLE for monitoring-only, High |

### Verdicts
| Sub-feature | Label | Conf. |
|---|---|---|
| Built-in Rec.709-style monitoring (Sony Gamma Display Assist) | VERY POSSIBLE | High (native feature; toggling it from a mod = POSSIBLE, Medium) |
| Custom 1D LUT monitoring | POSSIBLE | Low |
| Custom 3D LUT monitoring (display path) | POSSIBLE | Low |
| Custom 3D LUT via CamCore, monitor only | NOT POSSIBLE | High |
| `.cube` conversion (desktop) | VERY POSSIBLE | High (tool + 17 tests) |
| Custom LUT import to camera | POSSIBLE | Low |
| Multiple slots | POSSIBLE | Low |
| Adjustable intensity | POSSIBLE | Low (CamCore `Level` exists but is recording path) |
| LCD-only | POSSIBLE | Low |
| EVF | POSSIBLE | Low |
| HDMI | POSSIBLE | Low |
| Monitoring while preserving S-Log3 recording | VERY POSSIBLE for Sony's own assist; POSSIBLE, Low for custom LUTs | |

Closest viable alternative now: Sony's built-in Gamma Display Assist (menu) + desktop `.cube` tools. That is not a
custom monitoring LUT and must not be labelled as one.

---

## 6. Research round 2 (2026-12-13, static only)

### U5 — where the selected recording mode lives
- The encoder-mode lookup `0x639f1e78` is in `enc/imola_enc_param.cpp` (log `found config_start_param_avc index:%d`).
  It copies the request (`0x88` B) into the channel object at `+0x6e4` and stores the matched record at `+0x7e0`. Its
  only caller is `0x639f4622` in `enc/imola_enc_state.cpp`; the object is the encoder channel context, not a fixed
  global. **A HUD cannot read it at a fixed address**; it would need a read-only RAM search like `recset_probe`.
- Linux side: settings are read with `BackupManager::Bkup_Read_Setting_Attr(int, int, void*)` (used by
  `WrapperSettingUtil::readBackup` `0x2edbf1`, `isSlowAndQuickBackupOn` `0x2ef611`, `CmnRecUtil::getMovieMedia`,
  `CmnViewBigModelUtil::isHFR`, `isProxyRecordingOn`; 184 call sites). The Record Setting backup id was **not**
  identified statically.
- S&Q / HFR state is readable: `WrapperSettingUtil::isSlowAndQuickMovie` = `getExposureMode() − 0x3e ≤ 3`,
  `isHFRMode` = `getExposureMode() − 0x36 ≤ 3` (viewUnified2 `0x2eeb27`, `0x2eeb13`).
- libObj documents the internal enums: `RecFrameRate (0:60P / 1:60I / 2:30P / 3:24P / 4:120P / 5:240P)`,
  `ImgFrameRate (0:60_50 / 1:120_100 / 2:240_200)` (strings).
- Verdict unchanged: HUD FPS/format **POSSIBLE, Medium**. Best next step: a read-only camera probe of
  `Bkup_Read_Setting_Attr` ids, or the existing `recset_probe` kit.

### U9 — Sony widget setters usable as HUD data hooks
- Direct per-value setters (UI thread): `ACT_IconWbMode::UserSetProperty(int)` `0x4d6509`,
  `ACT_ISOSensitivity::UserSetProperty(int)` `0x4f17cd`, `ACT_IconIris::UserSetProperty(int)` `0x4f34fd`,
  `ACT_IconShutterSpeed::UserSetProperty(int)` `0x4b94cd`, `ACT_MeterIrisSS::UserSetProperty(int,int)` `0x4cec55`.
- Battery, recording timer, audio level, movie format and frame rate have **no** exported per-widget setter; they
  are updated through the generic widget property system (`AppWidgetBase`, `WidgetUpdateSync`). They are reachable
  only by finding their model reads.
- Effect: ISO / aperture / shutter / WB on the HUD → **POSSIBLE, Medium** (hook points identified, values' encoding
  not decoded). Battery % / remaining / audio / temperature stay **POSSIBLE, Low**.

### U6 — who receives the monitor-LUT command
- `0x63a56fdc` wraps the payload in a message (type 2, id `0x66`, channel, length) and posts it to mailbox
  `0x8f013a` (literal `0x63a57074`). The surrounding module is **VPH** (panel output: strings `vph_update_faceframe`,
  `vph_clk_ctrl_set_async_panel`, `vph_clk_port_output_enable_panel`). The payload `{0xB0, 0x35, idx}` has the shape of
  a register write to an external display device (device/opcode `0xB0`, register `0x35`, value = preset).
- Upstream a6700 evidence (prism-research E9868) shows separate `SetMonitorLut` executes for DevPanel / Dev / DevEvf /
  DevExtEvf, with HDMI on another path → **LCD and EVF are probably separately addressable** (preset level).
- Conclusion: Sony's monitor LUT is a preset register in the panel/EVF driver. Custom tables would mean writing
  unknown display-chip registers, which the project rules forbid until that chip's register map is known.
  Custom 1D/3D monitoring stays **POSSIBLE, Low** and **not ready for testing**. LCD-only vs EVF at preset level:
  **POSSIBLE, Medium** (upstream structure, not A7 III-verified).

### U8 — shutter step API in movie mode
- `CmnFnWrapper::GetShutterspeedRange` `0x2d3049` reads `vtable[0x60](0x15b)` and branches on
  `CmnFnWrapper::isMovieState` → the CmnFn shutter API is movie-aware (S).
- No direct `bl` caller of `SetNextFunctionValue` / `SetPreviousFunctionValue` and no importing library were found:
  they are reached through a function table (dial / custom-key dispatch). Verdict unchanged: nearest-stock auto shutter
  **POSSIBLE, Medium**; first step is a step-only test mod on the UI thread.

## 7. HUD blinking: renderer research (2026-12-16, static only)

**Camera facts** (`camera_logs/20261216_234239/cinema_hud.log`): the 10 ms keeper actually loops every ~32 ms
(~315 checks / 10 s). Sentinel wipes seen: 0–76 per 10 s, i.e. Sony rewrites our part of `0xfe33a000` only a few
times a second, yet every element blinks, and Recipe Lab's movie banner blinks too.

**What the movie OSD is** (map dumps `camera_logs/20261208_033913`, `_035600`): in movie mode im.elf maps exactly
one `0x96000` (640x480 RGBA4444) plane, `/dev/mem` `0xfe33a000`, at the VA where photo plane A was; photo mode
maps two planes (`0x22a80000`, `0x22b16000`), which the banner mods already treat as a double buffer.

**Renderer:** `libObj.so` carries Sony's "andromeda"/`ux::gfxeng` engine plus a GLES/EGL client (`.data` name
table at `0x1288460..`: `eglSwapBuffers`, `eglAsyncSwapBuffersDMP`, `eglDrawFrameModeDMP`, ...; no relocations,
no exported EGL symbols, no other library exports them). GPU access is `/dev/dmpgles2` (kernel `grm_gles.ko`,
only `sugilite_ioctl`); its open/ioctl set-up is at `libObj 0x739b40` (`ioctl 0x80048206`, `0xc0048202`).
`ux::gfxeng::GraphicsEngine` exports only `sys_getInstance`, `getFramebufferWidth/Height`, `updateResource` and
two font/layout setters: **no exported render, flush or swap entry to hook.** The `/dev/fb0` references
(`0x7a1xxx`) are MWF monitor/debug commands, not the renderer.

**Working hypothesis (fits the logs, unproven):** the movie OSD is double-buffered like the photo one. Sony
renders a frame only when something on screen changes (a few times a second) and alternates between
`0xfe33a000` and a second buffer that Linux never maps (the GPU/display reach it directly, likely
`0xfe33a000 ± 0x96000`). Our pixels exist in one buffer only, so the screen shows them half the time: blinking at
Sony's update rate, with only every other render wiping the buffer we watch. A faster redraw cannot fix that.

**Ways forward, in order:**
1. **Read-only probe (next):** map PAs `0xfe33a000 - 0x96000`, `0xfe33a000`, `0xfe33a000 + 0x96000` read-only
   from `/dev/mem` and sample their content (occupancy + hash) 20× over ~2 s in movie standby. If a neighbour
   holds the same icons and alternates, the double buffer is confirmed and the fix is simply to draw into both
   buffers (as the photo banner already does). Reads only display RAM, no registers, no writes.
2. If there is no second buffer: hook the GPU submit path (GOT slot of `ioctl` in libObj, `0x126d604`) in a
   logging-only diagnostic to find the frame-done ioctl, then draw right after it. Larger and riskier.
3. Native alternative today: Sony's own Grid Line and Marker Display (centre, aspect markers) are steady.

**Probe built (2026-12-16):** `research/tenbit/osdbuf_probe/` (outside this repo). `osd` samples the plane im.elf
maps; `osdnb` adds the two `0x96000` neighbours. PROT_READ `/dev/mem` maps only, unmapped before returning, 2.5 s
budget; Unicorn 10/10 with read-only fake maps. Not run on the camera yet.


**Live-view diagnostic result (camera 2026-12-17, `experimental/cinema_update/camera_logs/20261217_001525/`):**
double buffering next to the plane is **ruled out**.
- `od_map`: im.elf has exactly one OSD-sized map in movie standby, `fe33a000` (plus our own map of it); no second
  camera plane anywhere in `/proc/self/maps`.
- Neighbours `0xfe2a4000` / `0xfe3d0000`: 6607 / 7479 non-zero words of 9600, **0 shared** with the plane, changing
  16 / 38 times in 40 samples: unrelated working memory, not OSD copies.
- Plane: 2157 non-zero words; 40 samples in 867 ms (~22 ms apart); 8 distinct hashes that never repeat
  (`AAAAAAAAABCCCCCCCCCCCCDEEEEEEEEFFFFGHHHH`): Sony redraws the single plane **in place** every ~0.2-0.3 s,
  with single-sample in-between states (B, D, G) = a clear followed by a redraw within ~20 ms.
- Consequence: the HUD blink is the gap between Sony's in-place clear and our redraw (~20-30 ms keeper loop).
  Next useful measurement: which areas Sony repaints (tile map); a steady HUD needs either drawing only outside
  those areas, or a hook on Sony's (unexported) render path.
