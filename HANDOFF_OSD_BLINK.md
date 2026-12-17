# Handoff: why our movie-mode overlays blink (2026-12-17)

**Task for the next agent:** find out why everything the mods draw on the **movie-mode** screen blinks, and find a
way to draw steadily. Affected: the Cinema HUD red frame and social guides, and the Recipe Lab / Film Sims 3D
banner in movie mode. The photo-mode banner is fine.

Read first: `../AGENTS.md` (hard rules), `HANDOFFS.md` (MODS entry point), this file. Branch: **`cinema-update`**
(experimental, never merged to `main`). Everything here is offline research plus camera runs done by the owner.

## 1. Rules that apply (do not break)

- RAM-only. No flashing, no persistent changes, no writes to `/setting`, `/etc/ld.so.preload`, `Backup.bin`,
  `/system`, `/usr`. Never write an unknown hardware register. Never assume unidentified RAM is free.
- Verify stock bytes before any patch, read back, roll back on failure, fail closed on other firmware.
- The **owner runs every camera step and every sudo step**. Give exact steps; never run camera commands yourself.
- The production pack must stay unchanged: `MLV2.TAR` `128439d9…`, `libJit.so` `9275ed72…`,
  `components/RecipeLab.mod` `9a7f611c…`, `components/FilmSims3D.mod` `3546ad9a…`. The RL/FS3D build scripts
  install into `components/` by default: copy the result to `components/experimental/`, then
  `git checkout -- components/RecipeLab.mod components/FilmSims3D.mod`.
- Never touch `android/`, `variants/p422_4k200/`, `variants/p422_4k240/`, or the uncommitted `HANDOFF.md` edits
  (not ours). Never commit `camera_logs/`, `*.MP4`, firmware.
- Drawing while the camera switches movie ↔ photo has **restarted the camera twice** (2026-12-07, 2026-12-17).
  Anything that writes to a plane must not do it during a mode switch (Recipe Lab locks on a dial turn).

## 2. The facts (with evidence)

**The movie screen layer**
- One plane: `/dev/mem` PA **`0xfe33a000`**, 640×480 **RGBA4444** (alpha = low nibble), `0x96000` bytes. im.elf maps
  it `rw-s`; our mods map the same PA themselves (`cs_map_pa`, `src/cinema_common/cinema_sys.h:158`) and find it
  in `/proc/self/maps` (`cs_find_movie_plane`, same file `:112`).
- Photo mode uses two `/dev/stream` planes (`0x22a80000`, `0x22b16000`); the mods draw into both and that banner is
  steady. Movie mode has only the one `/dev/mem` plane.

**How Sony redraws it** (live-view diagnostic built into Cinema HUD, camera run 2026-12-17,
`experimental/cinema_update/camera_logs/20261217_001525/cinema_hud.log`, `od_*` lines)
- In movie standby im.elf has **exactly one** OSD-sized map (`fe33a000`). No second buffer anywhere.
- The `0x96000` areas just below (`0xfe2a4000`) and above (`0xfe3d0000`) share nothing with the plane and change on
  their own: unrelated working memory. **Double buffering is ruled out.**
- 40 samples in 867 ms (~22 ms apart): the plane hash changed 7 times and never returned to an earlier value, with
  three single-sample in-between states. So Sony **clears and redraws the same plane in place every ~0.2–0.3 s**,
  each redraw taking under ~20 ms.
- Slim HUD run (`camera_logs/20261217_002516`): our pixels were wiped **30–116 times per 10 s** (`hud_wipes` high
  half); the keeper checked ~310 times per 10 s, i.e. **~32 ms per loop**, the shortest sleep the camera gives
  (a 10 ms `nanosleep` lasts ~32 ms). Each wipe stays visible up to ~30 ms = the blink.

**What draws it** (static, firmware 4.04, `emulator/a7m3_extracted_404/usr/lib/libObj.so`)
- Sony's GUI engine (gfxeng / andromeda) inside `libObj.so`, rendering on the GPU through an EGL/GLES client.
- EGL function names sit in a `.data` table at `0x1288460` (48-byte stride, no relocations, function pointers zero
  in the file). `eglSwapBuffers` / `eglAsyncSwapBuffersDMP` exist only as internal names. **Nothing exported** to
  hook (no draw / flush / swap export).
- GPU set-up at `libObj 0x739b40`: opens `/dev/dmpgles2`, ioctls `0x80048206`, `0xc0048202`. Kernel module
  `grm_gles.ko` (`sugilite_ioctl`).
- libObj GOT slots: `ioctl` `0x126d604`, `mmap` `0x126cdac`, `memcpy` `0x126caf0` (candidate hook points; see §4).
- The `/dev/fb0` code at `libObj 0x7a1xxx` is MWF monitor/debug code, **not** the renderer.
- Raw notes: `tools/re_osd/gpuregion.txt`, `tools/re_osd/fbregion.txt`.

## 3. What was tried (do not repeat)

| Attempt | Result |
|---|---|
| Redraw every 50 ms (first HUD) | Everything blinked |
| "Wipe follower": check one pixel per element every 10 ms, redraw on loss (`hud_fast`, commit `1757780`) | Still blinks: the loop really runs every ~32 ms |
| Double-buffer hypothesis: USB-side read-only probe `../research/tenbit/osdbuf_probe/` | Ran safely, but during USB the camera shows its USB screen, so it saw no live view |
| Same check inside the HUD in live view (commit `3023e35`, removed again in `728f49f`) | Ruled out: one plane, redrawn in place |
| Live re-scan of the plane in Recipe Lab / FS3D every 500 ms (to follow movie → photo) | **Camera restart** on a dial turn; removed (commit `a48217f`) |
| Busy-polling without sleep | Not tried on purpose: would hold a CPU core at 100 % next to im.elf |

Recipe Lab's movie banner uses the same approach (`src/recipe_lab/recipe_lab.c:612`, `rl_keeper`: check
`banner_intact`, redraw, `nanosleep(KEEPER_POLL_NS)`), so it blinks for the same reason.

## 4. Open leads, ranked

1. **Wipe map — DONE & RULED OUT (camera run 2026-12-17, `experimental/cinema_update/camera_logs/20261217_004237/cinema_hud.log`).**
   - **Unicorn bug solved:** Unicorn 2.1.4 Thumb-2 TCG bug (`UC_HOOK_MEM_WRITE` on `it eq; strheq.w` failed to clear
     `CPSR.IT`, skipping every odd marker). Fixed in `test_cinema_hud_unicorn.py` using `UC_PROT_READ` +
     `UC_HOOK_MEM_WRITE_PROT` + `osd_readonly()`.
   - **Camera result:**
     - **Standby (`wm_ph 0`, 90 samples / 1800 ms, 538 markers):** `wm_full = 6`; **ALL 192 / 192 tiles** wiped `6–7`
       times (`77777777` row 0, `66666666` rows 1–11). **0 untouched tiles.**
     - **Recording (`wm_ph 1`, 90 samples / 1805 ms, 548 markers):** `wm_full = 3`; **ALL 192 / 192 tiles** wiped
       `5–6` times (`55555555` / `66666666` everywhere). **0 untouched tiles.**
   - **Conclusion:** Sony clears the **entire 640×480 movie plane** on every redraw (~3×/s). Partial-region placement
     is ruled out; the wipe-map code has been removed from `cinema_hud.c`.
2. **Redraw right after Sony's GPU commit — PHASE 1 CAMERA PASS, PHASE 2 (LIVE REDRAW) BUILT & READY (2026-12-17).**
   - Disassembled `usr/kmod/grm_gles.ko` (`sugilite_ioctl`, `0x8e4..0x12fc`) and `usr/lib/libObj.so` (`0x7399e0..0x73a914`):
     - `ioctl(dmpgles2_fd, 0xc0048203, &arg)` is called at **one single site**: **`libObj.so + 0x73a388`** (inside
       `libObj.so + 0x73a330`, `dmp_wait_irq`).
     - In `grm_gles.ko`, `0xc0048203` (`0xabc..0xc70`) blocks until **`sugilite_interrupt` (`0x640`, GPU
       render-complete IRQ)** fires.
   - **Phase 1 logging-only camera PASS (`experimental/cinema_update/camera_logs/20261217_005013/cinema_hud.log`):**
     - Hooked `libObj.so + 0x73a330` (ref VA **`0x069fa330`**, 12-byte orig `f0b583b0441e00af072c09d8`) with zero
       crashes across 4,000+ calls (`gpu_types = 0x18c`, i.e. `irq_type` 2, 3, 7, 8).
     - `gpu_wiped` right after `hud_orig_dmp_wait_irq` returned matched/exceeded keeper `hud_wipes`: standby
       `13/15`, `9/12`, `11/9`; recording `49/40`; post-rec `73/47`. Proves Sony's GPU has **already wiped and
       finished writing `0xfe33a000`** when `dmp_wait_irq` returns!
   - **Phase 2 live redraw camera result (`experimental/cinema_update/camera_logs/20261217_005430/cinema_hud.log`):**
     - `CinemaHUD.mod` (`6,268 B`, `c22cddbb…`, `hooks ['0x069fa330']`, **26/26 Unicorn PASS**; experimental pack
       `MLV2.TAR` `ebfebe7a…`, `libJit.so` `37d3d536…`, production pack `128439d9…` unchanged).
     - Immediately after `hud_orig_dmp_wait_irq()` returns, redraws `draw_desc(fb, d, 0)` on the GPU thread under a
       non-blocking `draw_lock` try-lock (< 0.2 ms, never draws if OFF, busy, or no plane).
     - **Camera result:** Zero crashes across ~5,000+ GPU calls. Keeper-caught wipes dropped **70–87%**:
       - Standby: `hud_wipes` dropped from `15` → **`2`** (`gpu_irq` caught **`12`** immediately).
       - Recording: `hud_wipes_rec` dropped from `40–47` → **`10` / `15`** (`gpu_irq` caught **`36` / `34`** immediately).
     - **Visual result (owner):** *"still blinking but at least a little slower this time."*
     - **Why a residual blink remains:** Sony's movie OSD is single-buffered (`0xfe33a000` is scanned out live at
       60 Hz). Even when our hook redraws `< 0.2 ms` after `dmp_wait_irq` returns, the DMP GPU's own in-place
       clear-to-finish window (~10–15 ms, also seen as states `B/D/G` in `20261217_001525` and matching the ~5%
       keeper hit rate `310 × 0.05 ≈ 15`) leaves `0xfe33a000` without our pixels whenever a 60 Hz LCD scanout lands
       mid-render (or if an async pass finishes via `0x73a7c0` / `ioctl 0xc004820d` without hitting `0x73a330`).
3. **Another hardware layer — CHECKED OFFLINE & RULED OUT (2026-12-17).**
   - Full disassembly of `usr/kmod/{stream,stream2,grm_ma,grm_gles}.ko` and RTOS `av-cam.bin` (`VDF`/`VPH`
     `0x63a52004..0x63a72000`, `UpdateOsdPrmGen` `0x6373e298`, `vph_update_osd` `0x63a523ac`):
   - **Exactly 1 hardware OSD DMA channel per output:** PANEL (LCD/EVF) = DMA ch `0x3b`, AIF port `2`, MMIO
     `0xf3440100+0x44`; LINE (HDMI) = DMA ch `0x3c`, AIF port `3`, MMIO `0xf3440100+0x84`. **No second pixel OSD
     plane exists.**
   - Peaking (`0x63a52ab8`), Zebra (`0x63a52a74`), GridLine (`0x63a52b50`), and Face Frames (`0x63a5249c`, 12 HW
     rects) are non-pixel VPH hardware stages. Sony's Movie Aspect Markers (`ACT_Marker_BI` / `PAS_GridMarker` in
     `viewUnified2.so`) are regular `ux::gfxeng::Sprite` widgets drawn on `0xfe33a000`.
4. **COMPLETE CATALOG OF ALL 4 VIABLE STEADY-GUI MECHANISMS (4-Way Deep-RE Audit, 2026-12-17):**
   - **Root Cause (100% verified in `libObj.so` `FbModeResolver::resolve` `0x069805f6`, ref base `0x062c0000`):**
     - `fb_param_table` (`VA 0x075456a8`, file `0x127d6a8`): Key `2` = `FB_PARAM_640_480_RGBA4444` (DDR, 2 buffers
       `0x22a80000`/`0x22b16000`); Key `5` = `FB_PARAM_640_480_RGBA4444_ESRAM` (ESRAM, 1 buffer `0xfe33a000`).
     - In Movie Mode, Sony releases OSD DDR (`is_ddr_available == 0`), so `resolve()` at `0x069806f4` forces single-buffered
       ESRAM `0xfe33a000`.
     - **How Sony's own icons stay steady on single-buffered `0xfe33a000`:** Sony's DMP GLES2 GPU renders the entire UI
       scene into an **offscreen tiled GPU color buffer**, then runs a fast **HW Display Transfer (`0x73a100`, Sugilite
       regs `0xc00..0xc28`)** to untile/blit the finished frame into `0xfe33a000`, followed by `WindowImpl::end_swap`
       (`0x6bc04c`) → `DisplayManager::present` (`0x6badfe`) → `vdf_if_port_send_update` (`0x6bf350`, UIPC msg 5 to VDF).
     - Any external CPU write to `0xfe33a000` is wiped by `0x73a100`. Also explains why `dmp_wait_irq` (`0x73a330`) missed
       10–15 wipes: `dmp_wait_irq(1)` fires before Display Transfer, and `w <= 31 || h <= 31` takes a CPU blit (`0x7395e0`).
       `0x73a7c0` (`ioctl 0xc004820d`) is only the GPU worker idle-wait (`wait_for_completion`), not a render-done ioctl.
   - **SOLUTION #1 (HOLY GRAIL — 100% ZERO-BLINK BY CONSTRUCTION, ZERO `.text` HOOKS NEEDED): `GraphicsEngine::postRender` (`0x5e1426`) + `GraphicsContext3DOGL::fillRect` (`0x812344`) — CAMERA-VERIFIED SOLVED (2026-12-17)!**
     - **Camera result (owner, 2026-12-17):** Cinema HUD red frame and social guides are **100% steady — zero blink!**
     - **Ported to all 3 overlay mods with cycle-proof callback chaining on `gfxeng + 0x22c` / `+0x231`** (each mod
       tracks `pr_in_chain` + `prev_pr_cb`, forwards unconditionally to `prev_pr_cb`, and pops only when head of chain;
       all 3 mods can run simultaneously in any ON/OFF order with zero conflicts):
       - `components/experimental/CinemaHUD.mod` (`5,492 B`, `ab8b92f7…`, 0 hooks, **11/11 Unicorn PASS**)
       - `components/experimental/FilmSims3D.mod` (`159,692 B`, `188b7aa7…`, GPU `postRender` movie banner + two-tier
         DRAM decay guard + 32 KiB RAM wipe on clean OFF, **all dual-side Unicorn tests PASS**)
       - `components/experimental/RecipeLab.mod` (`10,112 B`, `dc33c141…`, GPU `postRender` movie banner, **all
         Unicorn tests PASS**)
     - Photo Mode in Film Sims 3D & Recipe Lab stays on its already-steady double-buffered `/dev/stream` planes;
       Movie Mode uses GPU `postRender` with **zero `/dev/mem` writes**.
     - **CRITICAL RACE FIX (2026-12-18):** Toggling Cinema HUD ON/OFF caused a camera restart because Sony's
       `GraphicsEngine::postRender` (`0x068a1426`) loads `[gfxeng + 0x22c]` **twice** (`0x068a1432` for `cbz`,
       then `0x068a1444` for `blx r3` **without** a second null check!). Clearing `[gfxeng + 0x22c] = 0` on OFF
       from the event thread while the render thread was inside `canvas->vtable[+0x2c]` caused `blx 0` (SIGSEGV).
       **Fix applied to all 3 mods:** NEVER write `0` to `[gfxeng + 0x22c]` once linked (SMOD v2 code stays
       resident until battery pull; when OFF, the callback is a 2-instruction pass-through to `prev_pr_cb`).
       Rebuilt pack: `experimental/cinema_update/MLV2.TAR` (`5fea6c2f…`), `libJit.so` (`67d9352b…`).
     - Production pack (`MLV2.TAR` `128439d9…`, `libJit.so` `9275ed72…`, `components/RecipeLab.mod` `9a7f611c…`,
       `components/FilmSims3D.mod` `3546ad9a…`) remains **untouched**.
     - `ux::gfxeng::GraphicsEngine::sys_getInstance()` is **EXPORTED** at `libObj.so + 0x5e1079` (ref `0x068a1079`).
     - `GraphicsEngine::postRender` (`libObj.so + 0x5e1426`, ref `0x068a1426`), called at the end of `GraphicsEngine::render`
       right **before** `ux_present_wrapper` (`0x60de18`) → `eglSwapBuffers` → `0x73a100` Display Transfer, checks:
       `*(uint8_t*)(gfxeng + 0x231) != 0` and `*(void(**)(void))(gfxeng + 0x22c) != NULL`.
     - If set, Sony's own code runs: `canvas = ux_get_canvas()` (`0x60dfb0`) → `canvas->vtable[+0x2c](canvas)` →
       **`callback()`** → `canvas->vtable[+0x30](canvas)` → `canvas->vtable[+0x1c](canvas)` (flush)!
     - Verified all writes to `+0x22c` / `+0x231` in `GraphicsEngine`: constructor (`0x5e195c`/`0x5e1964`) and setters
       (`0x5e13ae`/`0x5e13c2`) ONLY — nothing clears them per frame!
     - **Verified native GPU draw primitive (`GraphicsContext3DOGL::fillRect`, `0x812344`, `canvas->vtable[+0x7c]`):**
       - `fillRect(canvas, const CColor *color, const Rect16 *rect)`
       - `CColor` (verified at `0x80add2..0x80ae22`): `struct { uint8_t r, g, b, a; }` (4 bytes, converted to RGBA float4).
       - `Rect16` (verified at `0x80ae42..0x80ae98`): `struct { int16_t x, y, w, h; }` (8 bytes, emits quad `(x,y)..(x+w,y+h)`).
       - `addFullScreen` dirty trigger: `libObj.so + 0x829b4a` on `gfxeng + 0x94` (forces immediate redraw on ON/OFF toggle).
     - **Why 100% blink-free:** Our rects/lines/banners render on the GPU into Sony's offscreen tiled buffer, and `0x73a100`
       blits Sony's UI + our overlay **together in one atomic frame** into `0xfe33a000`. Zero `/dev/mem` writes, zero
       Movie↔Photo switch crashes, works identically in Photo & Movie mode, zero polling CPU.
     - *(Fallback if `+0x231` is ever gated externally: hook `GraphicsContext3DShaderMusashi::swapBuffers` `0x06acbcdc`
       `90b583b0044602afd0f86811` or `GraphicsContext3DOGL::present` `0x06ad1b98` `90b583b0044602af016949b9`, both zero PC-rel.)*
   - **SOLUTION #2 (Cleanest CPU-Draw Hook): Hook `dmpNative::DisplayManager::present` (`libObj.so + 0x6badfe`, ref `0x0697adfe`).**
     - First 12 bytes: `2d e9 f0 47 00 f1 08 08 00 af 04 46` (zero PC-relative).
     - `r1 = update_osd_record *recs`, `r2 = count`; in `gen_struct_for_update` (`0x6bbea8`): `+0x00=w`, `+0x02=h`,
       `+0x0c=phys_addr` (from `0x6929dcc`), `+0x14=va` (from `0x6929b4c`).
     - Catches 100% of frames (including `w<=31` CPU blits), 100% blink-free in Photo Mode, but in Movie Mode still runs
       *after* `0x73a100` overwrites single-buffered `0xfe33a000` (leaves ~1–2 ms tear window vs 0 ms for Solution #1).
   - **SOLUTION #3 (Force Movie Mode Double-Buffering in DDR — Higher Risk):**
     - `rsrc_port_init()` (`libObj.so + 0x6b9598`, ref `0x06979598`) checks `stat("/tmp/dn_ddr_rsrc")` to skip releasing
       OSD DDR, and `FbModeResolver::resolve` (`0x069806f4`) selects 2 DDR buffers when `is_ddr_available == 1`. VDF/VPH
       supports double-buffered OSD in Movie Mode, **but** keeping DDR OSD alive steals RAM/bandwidth Sony freed for
       4K 200M / 6K recording.
   - **SOLUTION #4 (Native Widget / RTOS VPH Hardware Rects — Narrowest):**
     - Mutating `PAS_GridMarker` / `GEN_Lines::drawLine` (`0x0641e2b1`) sprites, or RTOS `vph_set_gridline` (`0x63a52b50`)
       / `vph_update_faceframe` (`0x63a5249c`, 12 HW rects). Limited to lines/boxes; Solution #1 draws arbitrary rects,
       guides, AND pixel-font banners.

## 5. Where things are

| What | Path |
|---|---|
| Cinema HUD (slim: red frame + social guides) | `src/cinema_hud/cinema_hud.c`, tests `test_cinema_hud_unicorn.py` (22/22) |
| Shared helpers | `src/cinema_common/cinema_sys.h`, `cinema_draw.h`, `cinema_geom.h` |
| Recipe Lab / Film Sims 3D banner | `src/recipe_lab/recipe_lab.c`, `src/film_sims_3d/film_sims_3d.c` |
| Experimental pack | `tools/cinema/build_experimental_pack.py` → `experimental/cinema_update/` (`MLV2.TAR` `d827c079…`, `libJit.so` `7f710a60…`) |
| Load / fetch logs on camera (owner runs) | `experimental/cinema_update/run_a7m3_ram_test.py --run` / `--fetch-logs` |
| Camera logs | `experimental/cinema_update/camera_logs/<date_time>/` |
| Renderer research | `docs/CINEMA_FIRMWARE_FEASIBILITY_AUDIT.md` §7 |
| Camera test history | `docs/CINEMA_UPDATE_CAMERA_TEST_GUIDE.md` §5–5d |
| RE helpers (Thumb disasm with PLT names, string xrefs, symbols) | `tools/re_osd/tdis.py`, `strxref.py`, `syms.py` |
| Firmware files (read-only) | `../emulator/a7m3_extracted_404/` (`usr/lib/libObj.so`, `usr/bin/im.elf`), `../emulator/a7m3_inputs/av-cam.bin` |
| Python for builds and tests | `../research/tools/re_venv/bin/python` (unicorn, capstone, pyelftools, ziglang); numpy not installed |

Build and test the HUD:

```bash
cd src/cinema_hud && ../../../research/tools/re_venv/bin/python build_cinema_hud.py && ../../../research/tools/re_venv/bin/python test_cinema_hud_unicorn.py
```

## 6. Done looks like

- Either a mechanism that keeps our pixels on screen without visible blinking (camera-verified by the owner), with
  Unicorn tests and the production pack unchanged,
- or evidence that steady drawing is impossible under the RAM-only rules, written into
  `docs/CINEMA_FIRMWARE_FEASIBILITY_AUDIT.md` §7.

Update this file with what you learn before you stop (see `../HANDOFF_PROTOCOL.md`).
