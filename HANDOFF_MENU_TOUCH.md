# Handoff — Menu Touch Full on the A7 III (ILCE-7M3 FW 4.04)

**Date:** 2026-12-08 (camera run `camera_logs/20261208_011156/`, pack `a8de140d`)
**Pack directory:** `/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/mods_menu_custom/`
**Main handoff:** `HANDOFF.md` (§4.27 build history, §4.28 log format). This file replaces both as the starting point for Menu Touch Full (MTF) work.

---

## 1. Status

| Area | State |
|---|---|
| Touch in the stock MENU tabs (Camera1 … My Menu) | **WORKS on the camera** (user-confirmed 2026-12-08). Tab taps, row select/enter, page swipe. |
| Touch in the **MODS** tab (Tab 7) | **DOES NOT WORK.** The user can't tap any mod or option there. **Open item.** |
| Rest of the pack (Recipe Lab, Film Sims 3D, Arri Curves, Mods Tab Look) | Unchanged, camera-verified earlier (`HANDOFF.md` §4.18–§4.26). |

The earlier "no touch at all" report (`HANDOFF.md` §4.27) is not explained. The code that now works is the same upstream fix with the diagnostic log added (no logic change). Possible causes: in that earlier test MTF was not switched ON, or the Touch Operation setting was different. The user was asked about Setup → Touch Operation but has not answered yet.

---

## 2. What is in the pack now

- **Component:** `components/MenuTouchFull.mod` (5104 B, code 4732, bss 664 = 632 state + 32 diag).
  - Built from bionz-x-research main `76e5cd2462`, which includes the 7M3 fix commit `c642def`.
  - The live-touch callback (`/tmp_bt/mods/.live_touch_cb`) is compiled out.
  - The RAM-only diagnostic log is compiled in (`-DMT_DIAG`).
- **Sources:** `src/menu_touch_full/`:
  - `menu_touch_full.c`. Snapshots: `.upstream_76e5cd2` (upstream), `.pre_diag` (before the log).
  - `menu_touch_full_trampoline.S`.
  - `build_menu_touch_full.py`: Homebrew clang `-mno-movt` + zig ld.lld. Use `--no-install` to build only.
  - `test_mtf_v2_unicorn.py`: 65 checks. Run as `re_venv/bin/python -I test_mtf_v2_unicorn.py build`.
- **Pack:** `MLV2.TAR` sha256 `a8de140df982bf74e66d3648856c3a2183158f6bddeaa40fcce59da9d02ea355`, `libJit.so` `9883c617...`. Runner `--fetch-logs` also fetches `/tmp_bt/mods/menu_touch_full.log`.
- **Backups:**
  - `backup_pre_mtfdiag_20261208/`: pack `d6949826`, MTF fix without diag.
  - `backup_pre_mtffix_20261208/`: pack `3317df10`, old MTF; also holds the no-diag component.

---

## 3. What the camera log shows (`camera_logs/20261208_011156/menu_touch_full.log`)

Log format: `HANDOFF.md` §4.28. `st 00000032 AABB00SS` is upstream's tab-navigation trace: target tab `AA`, current tab `BB`, key steps `SS`.

- **Hooks and checks pass:** every tap logs `prs`/`rel` with `system == primary` (`00098638`). Lookup is OK (`lkp 1275d008 0`). The menu vtable is accepted (`vt 1585e498 1`; this is the relocated `0x14c41498`, since the camera's viewUnified2 sits at a different base).
- **Stock tabs work:**
  - Tab taps finish at stage `0x109` (keys sent) or `0x10a` (direct switch).
  - Row taps finish at `0x112`: `key 15010082` DOWN ×2, then `key 15010062` ENTER.
- **The MODS tab is where it breaks.** The first tap of the session was made with Tab 7 selected: `st 32 01070000`, i.e. target 1, current tab 7, **0 steps (ok = 0)**.
  - `tab_pages(root, 7)` returned 0 because the MODS tab is not a Sony setting node, so MTF fell back to the direct switch (`0x10a`).
  - The same node checks guard rows and pages, so in Tab 7 every row tap exits early, almost certainly at stage `0x10c`/`0x10d`/`0x10e`.
  - Not captured: the log hit its **400-line cap** before the user's MODS row taps. 232 of the 400 lines are `key` lines, one per posted key, and a jump from Tab 1 to Tab 7 posts about 40 RIGHT keys. No `off` summary was written.
- **Side observation:** jumping Tab 1 → Tab 7 sends 0x2b = 43 RIGHT keys (walks every page of tabs 1–6). A later tap still reported current tab 1, then tab 5, so some long key bursts seem to land short or get eaten. LEFT from Tab 1 wraps to MODS in one key (`HANDOFF.md` §4 QEMU notes), so the shorter direction should be used.

## 4. Why the MODS tab fails (from source)

Tab 7 is not a Sony menu. The loader core (bionz-x-research `tools/native_camera/mlv2/core.c`, "fake-node technique") builds it from its own structures: `fake_root`, `mods_tab_node`, `page_nodes[2]`, `item_nodes[12]`, all with the core's **own vtable** (`c->vtable[72]`, `vtable_bind()`):
- `vtable[4]` = `node_child_count` (count comes from `Node.child_count`).
- `vtable[9]` = `node_child` (1-based).
- `vtable[10]` = `node_cur_child`, which always returns child 1.
- `vtable[12]` = `node_cur_idx`, which **always returns 1**.
- `vtable[23]` / `[32]` / `[40]` = int prop / resid prop / disabled.

MTF assumes real Sony nodes everywhere below the root:
- **Vtable checks:** `rd32(node, 0) != MT_VT_SETTING_NODE (0x14579428)` rejects the tab, page and row nodes (stages `0x10c`, `0x10d`).
- **Counts:** `rd32(node, 8)` reads Sony's child count. The fake `Node` layout may differ.
- **Fixed firmware functions:** `MT_NODE_SEL_INDEX` / `MT_NODE_IDX_CHILD` (`0x14286c03` / `0x14286ba7`) are called directly instead of through the node's vtable.
- **Row check:** `rd32(menu, MT_TAB_ROW) != row_sel - 1`. Because `node_cur_idx` always says 1, this fails whenever the cursor isn't on row 1 (stage `0x10e`).
- **Tab jumps:** `tab_pages()` returns 0 for Tab 7, so keyed tab jumps to or from MODS fall back to the direct switch.

## 5. Next steps

1. **Make the log usable first:**
   - Log keys as one line per burst (`key <id> <count>`) instead of one per key.
   - Raise the cap (e.g. 1000).
   - Log `rd32(node, 0)` and the counts at stages `0x10c`–`0x10e` so the exit reason in Tab 7 is explicit.
2. **Camera run focused on MODS:** MTF ON → MENU → LEFT to MODS with the key → tap each mod row once → tap an option inside a mod submenu (e.g. Recipe Lab, Film Sims 3D) → MTF OFF → `--fetch-logs`. Confirm the exit stage.
3. **Fix, preferably keys-only for Tab 7:**
   - When the current tab is the last tab and its node is not `MT_VT_SETTING_NODE` (or its vtable equals the core's fake vtable, i.e. `rd32(tab_node, 0)` is the core's), skip the node checks.
   - Work out the tapped row from the row hit boxes (`MT_TAB_ROWS + r * MT_TAB_ROW_STRIDE`, already used by `is_hit`). Take the current row from `rd32(menu, MT_TAB_ROW)` (the real cursor), not from `selected_index`.
   - Then post `DOWN`/`UP` × difference, and `ENTER` when the tapped row is already selected.
   - This only uses the stock key path, which the core already handles for Tab 7.
   - The alternative is to call the node's own vtable (`[4]`, `[9]`, `[12]`). But `[12]` always returns 1, so the cursor must still come from `MT_TAB_ROW`.
4. **Mod submenus / options:** Recipe Lab, Film Sims 3D and the others open their own views or popups. Check whether `handle_popup_touch` (upstream `MTD` 38–42 = `st 26..2a`) recognises them. If not, add a keys-only fallback the same way.
5. **Tab jumps:** use the shorter direction (wrap LEFT/RIGHT), and treat `tab_pages() == 0` for Tab 7 as 1 page instead of failing.
6. **After each change:**
   - Rebuild: `re_venv/bin/python src/menu_touch_full/build_menu_touch_full.py`.
   - Run the Unicorn test; add a fake-node case with a stub vtable whose `[12]` returns 1.
   - Repack: `re_venv/bin/python build_custom_pack.py`.
   - Run `test_run_a7m3_ram_test.py` and `run_a7m3_ram_test.py --check`.
   - Camera test.

## 6. QEMU notes (touch can't be tested there)

- **Boot:** `TOUCHSCREEN=1 bash emulator/run_tab7_evidence/boot_tab7.sh`. Then run `wizard.sh`, **`set_pwr_save_30.sh`** (otherwise the screen blacks out after 60 s), and `inject_and_menu.sh`.
- **Touch input:** QMP `input-send-event` reaches the panel only with `"device":"vph","head":0` (see `emulator/run_tab7_evidence/mtffix/tap.sh`). The panel is read (I2C bursts), but no `prs`/`rel` ever reaches the MTF hooks, on any screen. QEMU is useful only for install, logging and no-crash checks.
- **Addresses:** QEMU's libObj loads at `0x061d6000` (−0xea000 from the reference), so the hooks are at `0x067bcdd8`/`0x067bcee4` there.
- **Other QEMU:** never touch the user's other QEMU (PID 6182). Kill only `qemu-system-arm.*run_tab7/`.

## 7. Rules (unchanged)

- 100% RAM-only. Never write `/setting`, `/etc/ld.so.preload`, `Backup.bin`, `/system`, `/usr`.
- Forbidden addresses: `0x6433ccac`, `0x635d6106`, `0x63957d66`, `0x63957fe2`.
- The user runs all `sudo` commands. Don't run `--run` without their go-ahead. Only unmount disks named "Sony DSC Media".
- MTF posts keys through `0x06b23f88`, which Recipe Lab and Film Sims 3D also hook. They see the posts as real key presses, and auto-lock may trigger.

## 8. Ready-to-paste prompt

> Read `/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/mods_menu_custom/HANDOFF_MENU_TOUCH.md`. Menu Touch Full works in the stock MENU tabs on my A7 III FW 4.04, but in the MODS tab I can't touch any mod or option. Do §5: compact the key logging, add a keys-only path for the loader's fake MODS-tab nodes (and mod submenus), test offline and in QEMU, rebuild the pack, then tell me what to tap on the camera. RAM-only; I run the sudo commands.
