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

1. **Wipe map (half built, parked).** Find out whether Sony clears the whole plane or only areas (around its icons).
   If only areas, elements placed elsewhere would be steady. Parked code: `src/cinema_hud/cinema_hud.c.wipemap_wip`
   and `test_cinema_hud_unicorn.py.wipemap_wip` (3 faint `0x0001` markers per 40×40 tile, 16×12 grid, 90 samples,
   standby and recording, logs `wm_*`). **It fails its own Unicorn tests:** after the run half of the markers are
   left on the plane (288 of 576), and earlier variants showed one marker offset computed differently between
   loops, plus an unmapped read at address `0x3` when the offsets came from a `static const` table. Undefined
   symbols in the object are only `__aeabi_uidiv`, `__aeabi_unwind_cpp_pr0/1`, so no stray `memset`. Find whether
   this is a code-gen / `.rodata` placement problem in the SMOD build (`build_cinema_hud.py`, `mod_v2.ld`) or a
   Unicorn harness problem **before** trusting any camera result from it. The committed HUD (`728f49f`) does not
   contain this code.
2. **Redraw right after Sony's GPU commit.** Hook libObj's `ioctl` GOT slot (`0x126d604`) in im.elf to see which
   `/dev/dmpgles2` ioctl ends a frame, then redraw just after it. Unknowns: whether the GPU finishes the clear
   *after* that ioctl returns (then we would still be overwritten), whether a GOT hook is acceptable under the
   loader's hook rules, and thread safety. First step should be a logging-only hook (counts and timestamps per
   ioctl number), no drawing.
3. **Another hardware layer.** Check whether the display controller composites a separate OSD layer above the GPU
   plane (panel-output "vph" module, kernel modules list, `/proc/iomem`). Do not write any register you have not
   identified.
4. **Draw through Sony's own GUI engine** (add an object to gfxeng's scene so Sony draws it each frame). Steady by
   design, but a large reverse-engineering job.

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
