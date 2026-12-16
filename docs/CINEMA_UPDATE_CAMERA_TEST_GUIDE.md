# Cinema Update — camera test guide (owner-run)

EXPERIMENTAL pack from branch `cinema-update`. Everything is RAM-only; a battery pull (10–15 s) always returns the
camera to stock. Run the steps in order and stop at the first failure. Nothing is installed automatically.

Pack: `experimental/cinema_update/` — `MLV2.TAR d827c079…`, `libJit.so 7f710a60…` (2026-12-16: HUD "On + mode" + 10 ms wipe follower; Recipe Lab and
Film Sims 3D follow the movie/photo plane switch; experimental copies in `components/experimental/`).
Mods in it: Pro 422 Advanced, Cinema HUD, Film Sims 3D, Recipe Lab, Arri Curves, Full Touch Menu,
Remove NTSC/PAL Banner, 6K 24p/30p, Mods Tab Look. (Pro 422 Bitrate is replaced by Pro 422 Advanced.)

## 0. Load the pack

1. Camera: NTSC, **Bluetooth Function Off**, **USB Connection Mass Storage**. Pull the battery 10 s, power on.
2. Connect USB. Unmount only volumes named *Sony DSC Media*:
   ```bash
   diskutil list
   ```
   ```bash
   diskutil unmountDisk /dev/diskN
   ```
3. From the repo:
   ```bash
   cd experimental/cinema_update && sudo ../../.venv/bin/python run_a7m3_ram_test.py --run
   ```
4. Unplug USB. MENU → tab 7 **MODS**. Expect both **Pro 422 Advanced** and **Cinema HUD** listed, both off.

## 1. Cinema HUD — standby soak (thread safety of the recording query)

1. MODS → Cinema HUD → open its submenu. Check the 8 rows: Red Frame, Frame Blink, Cine Guide, Social Guide,
   Rule of Thirds, Center Cross, Status Line, Rec Detect. Status Line has 3 choices: Off, On, **On + mode** (default).
   Leave it on **On + mode**, others default. Back, turn it **ON**.
2. Leave MENU, dial on Movie, 4K 24p 100M. Expect a small status line `STBY  4K 24p 100M` (plus `P422 …` if Pro 422
   is on for 4K 24p) and no red frame. `-- --` means the settings read was refused: send `cinema_hud.log` (`hud_bk`).
2b. Change Record Setting to HD 30p, HD 60p, HD 120p, 4K 30p (leave the menu each time). Within about 1 s the line
   must show `HD 30p 50M`, `HD 60p 50M`, `HD 120p 100M`, `4K 30p 100M`. NTSC only: in PAL the labels are not verified.
   If anything freezes here, set Status Line to **On** (no settings reads) and report.
3. Leave the camera in standby **5 minutes**, touching nothing. Any freeze, reboot or error → stop, pull battery, report.

## 2. Red frame

1. Record 10 s. The red frame must appear within ~0.5 s of the REC start and the status shows `REC mm:ss`.
2. Stop. The frame must disappear within ~0.5 s.
3. Repeat with Red Frame = Thin / Medium / Thick and Frame Blink On.
4. Start recording, open MENU, close it, press DISP through all views. The frame must come back after each.
5. Card nearly full (or a card with ~10 s left): record until the camera stops. The frame must go away.
6. Rec Detect = Off: no frame ever appears (this is the safe fallback if step 1 showed problems).

## 3. Guides

1. Cine Guide 2.39:1, then 2.35:1, 4:3; Social Guide 1:1, 4:5, 9:16; Rule of Thirds; Center Cross.
2. Compare with the live image: the 2.39 lines must sit on a 16:9 image's top/bottom evenly; take a photo of the LCD
   for each. (The geometry assumes the 16:9 image occupies 640×405 at y = 37 of the movie overlay; this is the main
   unverified assumption.)
3. Check that Sony's focus box, warnings and menus still show above/through the guides.

## 4. HUD off

Turn Cinema HUD OFF: everything it drew must disappear. Turn it ON/OFF 5 times quickly.

## 5. Pro 422 Advanced — defaults

1. Open its submenu: 6 rows (4K 24p, 4K 30p, HD 24p, HD 30p, HD 60p, HD 120p). Defaults: 422 200M, 422 200M,
   422 194M, 422 194M, 194M+v7h, 422 200M (same as the production Pro 422 Bitrate).
2. Turn it ON. Because HD 60p includes v7h: **unplug USB, power switch OFF 5 s → ON** (no battery pull).
3. Record 10 s each in 4K 24p and HD 120p; check on the Mac: `High 4:2:2`, `yuv422p10le`, about 200 Mb/s.

## 6. Pro 422 Advanced — per-mode options

1. Set 4K 24p = **Stock**, leave others. Record 4K 24p: must be stock (`High`, 4:2:0 8-bit, ~100 Mb/s).
2. Set 4K 24p = **422 150M**: record, expect ~150 Mb/s 4:2:2 10-bit.
3. Set 4K 24p = **422 100M** (never tested before): record 30 s of a detailed moving scene. Report bitrate and any
   stutter or "recording stopped" message.
4. Start recording, then try to change a row in the submenu (if the camera lets you open it): the change must not
   apply until you stop (the log shows `p4a_rec_deferred`).
5. With **6K 24p/30p ON**, turning Pro 422 Advanced ON must fail (log `p4a_6k_on`).

## 7. Logs and back to stock

1. Plug in USB (Mass Storage), unmount, then:
   ```bash
   cd experimental/cinema_update && sudo ../../.venv/bin/python run_a7m3_ram_test.py --fetch-logs
   ```
   This copies `cinema_hud.log` and `pro_422_advanced.log` (plus the others) to `experimental/cinema_update/camera_logs/`.
2. Pull the battery 10–15 s.

Report for each step: pass / fail / what you saw, plus the clips' file names.

## 5. Fixes from the 2026-12-16 run

1. **HUD blinking** (frame, status, thirds all blinked): the HUD now checks its pixels every 10 ms and redraws as soon
   as Sony wipes them. Look at standby and recording: steady, faint flicker, or still blinking? `cinema_hud.log` has
   `hud_wipes` / `hud_wipes_rec` every 10 s for 2 minutes (`<redraws:16><checks:16>`, ~1000 checks = 10 ms works).
2. **Recipe Lab / Film Sims 3D banner after movie -> photo**: turn the mod ON in movie (banner shows), turn the dial to
   photo. The banner must appear in photo within about half a second, and a d-pad press must keep it there. Then back
   to movie: press a d-pad key, the banner must show in movie again. Logs: `osd_follow`.

### 5a. Camera result 2026-12-16 23:42 (logs `camera_logs/20261216_234239/`, pack `da68a6ba`)

- **HUD still blinks.** `hud_wipes` shows about 315 checks per 10 s, so the loop runs every ~32 ms, not 10 ms
  (sleep granularity). Redraws after a wipe were 0 to 76 per 10 s. Sony's movie OSD is drawn through its own
  EGL/GLES engine inside `libObj.so` (`eglSwapBuffers` and `eglAsyncSwapBuffersDMP` are internal, not exported),
  so redrawing after a wipe cannot remove the gap. A steady HUD needs drawing in step with that engine (research).
- **Banner lost in photo:** no `osd_follow` in the log. Cause: our own never-unmapped `/dev/mem` map of the movie
  plane shows up in `/proc/self/maps`, so the scan still saw "movie" after the dial went to photo. Fixed in pack
  `4acadbd4`: own maps are ignored and the camera's photo views win; the Unicorn test now includes our own map
  line (old builds fail it).
- **Film Sims 3D ERR 25:** `install_refused 19`, `region_busy 04869e2c`: the guard area above the kit window holds a
  word 11 bits away from the RTOS fill (limit 10). Safety refusal, unchanged code; the look switching still logged.


### 5b. OSD buffer diagnostic (pack `f9827904`, 2026-12-17)

The USB-side probe (`research/tenbit/osdbuf_probe`) ran cleanly but saw the camera's USB screen, not live view
(im.elf had the photo planes mapped, `0xfe33a000` static). Neighbour reads were safe. Cinema HUD now runs a one-shot,
read-only diagnostic 3 s after the movie plane appears: `od_map`, `od_nz*`, `od_sh*`, `od_chg` and 40 hashes per
area in `cinema_hud.log`. Drawing pauses about 1.3 s once.

### 5c. Camera restart 2026-12-17 (pack `f9827904`): live plane-following removed (pack `9a8ed7ab`)

Recipe Lab ON in movie, dial turned to photo: the camera restarted (no logs; the restart wiped them). The build
re-scanned the planes every 500 ms in the keeper and before every draw, so it could write while im.elf was switching
planes, the same situation the dial auto-lock was added for after the 2026-12-07 restart. Removed in both mods: the
plane is chosen only at ON/OFF again and a dial turn still locks (the banner goes away by design). Kept: our own
never-unmapped movie map is ignored and the camera's photo views win, so **ON in photo after a movie session** now
draws a visible banner (old builds drew it into the hidden movie plane; new Unicorn M3 test, old builds fail it).

### 5d. Cinema HUD slimmed (pack `d827c079`, 2026-12-17, user decision)

Kept only what the stock firmware lacks: **Red Frame** (Off/Thin/Medium/Thick), **Frame Blink**, **Social Guide**
(Off/1:1/4:5/9:16). Removed: Status Line (REC/STBY/mode/P422/FS3D text), Cine Guide, Rule of Thirds, Center Cross
(use Sony's Grid Line / Marker Display), Rec Detect (the recording query is always on and still fails closed on
non-4.04 bytes), the libbackup Record Setting read, the Pro 422 / FS3D read-only maps and the OSD diagnostic.
Sections 1-4 above that mention the removed items no longer apply. Known: Sony clears and redraws the movie plane
every ~0.2-0.3 s, so the red frame and guides still flicker briefly (diagnostic 2026-12-17, audit §7).

Camera check: load the pack, MODS → Cinema HUD submenu shows 3 rows; ON in movie standby shows nothing unless a
Social Guide is set; record 10 s → red frame only (no text); stop → frame gone; OFF → nothing left.

**Camera 2026-12-17 (`camera_logs/20261217_002516`, pack `d827c079`):** works, still flickers (user). Recording
query followed every start/stop (`hud_rec` 1/0 x3), 3-row menu and option changes logged, no freeze. Sony wiped our
pixels 30-116 times per 10 s (`hud_wipes` high half); the keeper checked ~310 times per 10 s (~32 ms, the
camera's shortest sleep), so each wipe is visible for up to ~30 ms: the flicker is the redraw delay, not a bug.
