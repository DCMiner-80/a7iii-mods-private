# Handoff — Safe SD-Card Auto-Boot Companion for Sony A7 III (`ILCE-7M3` FW `4.04`)

**Date:** 2026-12-09
**Upstream Attribution:** `src/sd_boot/sd_boot_hook.c` and `src/sd_boot/sd_boot_ilce7m3.sh` are forked from **[ivica00](https://github.com/ivica00)** / **[AlphaPrism-dev/prism-research](https://github.com/AlphaPrism-dev/prism-research)** (`tools/native_camera/mlv2/sd_boot_hook.c` and `tools/native_camera/mlv2/sd_boot_ilce7m3.sh`, MIT License — see `LICENSES/MIT-prism-research-ivica00.txt`).
**Status:** **100% OFFLINE-PROVEN** (built, audited, 6/6 Unicorn PASS, 3-boot QEMU `sony-a7m3` cold-boot + hot-eject + no-SD stock + clean-uninstall PASS). **NOT YET INSTALLED ON PHYSICAL CAMERA** (zero changes made to camera flash or to the working RAM-only USB pack).

---

## 1. Architecture & Safety Guarantees

No bootloader, kernel, `/system`, or `/usr` files are touched. Only **4 tiny user-space files** live on the camera's writable flash partitions (`/setting` and `/etc`), while **`MLV2.TAR` and all 6 `.mod` files stay on the SD card and run 100% in RAM (`/tmp_bt` tmpfs):**

| Flash Path | Built Artifact (`src/sd_boot/build/`) | Size | SHA-256 | Audit |
|---|---|---|---|---|
| `/setting/mlv2_sd_boot_hook.so` | `mlv2_sd_boot_hook.so` | `2,180` B | `a88dbcdc3eba4ee0385efcb9c58b9bd9fd7300c948a4d3824faad1857f2b18fb` | `-nostdlib`, `0 DT_NEEDED`, `0` undef, `0` VFP/NEON |
| `/setting/mlv2_card_read.elf` | `mlv2_card_read.elf` | `10,160` B | `c8a8c028d21995826ae21b1675c07c0cf6f02c45c62fdc44946f9bd495cd532c` | static soft-float musl, `0 DT_NEEDED`, `0` VFP/NEON |
| `/setting/mlv2_sd_boot.sh` | `mlv2_sd_boot.sh` | `5,153` B | `8ca6522bd1b7271ba8af9206cb31d2138b6f655ff2cc98b8b2e48638fc070771` | Pinned to live 6-mod `MLV2.TAR` (`ba116dfa…`) |
| `/etc/ld.so.preload` | single line `/setting/mlv2_sd_boot_hook.so` | `30` B | — | Written **dead last** via atomic `mv` |

### Built-In Anti-Brick Guards
1. **Strict process filter (`sd_boot_hook.c`):** Constructor returns immediately (0 forks) unless `/proc/self/exe == /usr/bin/im.elf` AND `uid == 0`.
2. **Zero external dependencies:** `mlv2_sd_boot_hook.so` has `0 DT_NEEDED` and `0` VFP/NEON instructions — cannot fail dynamic linking on any camera binary.
3. **Pull SD card (or add `MLV2.OFF` on SD) = 100% stock boot:** Worker exits cleanly; camera boots stock with zero mods.
4. **Hot card removal:** Worker checks card every 2 s; removing the card creates `/tmp_bt/mlv2/sd-disabled` so `core.bin` turns mods OFF and restores stock MENU.
5. **SHA-256 + member name + `guard check` verification:** Refuses corrupt/tampered `MLV2.TAR`, rejects any disallowed tar path, and refuses unless `guard check` reports `STATE hooks=stock v1_build=-1 shim=zero`.
6. **Atomic install rule (E0807 lesson):** NEVER overwrite `/setting/mlv2_sd_boot_hook.so` in place while preloaded — always write `*.new`, verify SHA-256, and `mv` atomically.
7. **Kill switch & clean uninstall:** `/setting/disable_sd_boot` disables the hook; `rm -f /etc/ld.so.preload /setting/mlv2_*` restores 100% factory flash.

---

## 2. Offline Verification Receipts (2026-12-09)

- **Build & Binary Audit (`src/sd_boot/build_sd_boot.py`):** PASS (`0 DT_NEEDED`, `0` undef, `0` VFP/NEON).
- **Unicorn ARMv7 (`src/sd_boot/test_sd_boot_hook_unicorn.py`):** **6/6 PASS** (non-target binaries return 0 forks; non-root returns 0 forks; `disable_sd_boot` returns 0 forks; missing worker returns 0 forks; parent reaps intermediate child; detached grandchild execs `/bin/sh /setting/mlv2_sd_boot.sh`).
- **QEMU `sony-a7m3` 3-Boot Cold-Boot Proof (`emulator/a7m3_sd_boot_test.img`, disposable `run_sdboot_installed.qcow2`):**
  - **Boot 1:** RAM dry-run `LD_PRELOAD=/tmp/sd/HOOK.SO /bin/busybox true` → `DRYRUN_OK`; atomic install + SHA-256 verify → `INSTALL_OK`.
  - **Boot 2 (Cold boot WITH SD card, zero USB / zero manual commands):** Automatically logged `A7M3_SD_WORKER_START` → `A7M3_SD_READY im_pid=158` → `FREEZE_PARKED tid=618` → `INSTALLED` → `RESUME result=0` → **`A7M3_SD_INSTALLED`** with all 6 `.mod` files (`ArriCurves`, `FilmSims3D`, `MenuTouchFull`, `ModsTabLook`, `Pro422Bitrate`, `RecipeLab`). Hot card eject cleanly created `/tmp_bt/mlv2/sd-disabled`.
  - **Boot 3 (Cold boot WITHOUT SD card + clean uninstall):** Camera booted **100% stock** (`im.elf` pid 158 healthy, `/tmp_bt/mods` absent); uninstall removed `/etc/ld.so.preload` + `/setting/mlv2_*` cleanly (`UNINSTALL_OK`).

---

## 3. Next Step Before Any Physical Camera Install

Before ever writing `/etc/ld.so.preload` on the real A7 III:
1. Build a **dedicated USB installer + uninstaller script** (using the same Jiritsu `libJit.so` transport as `run_a7m3_ram_test.py`) with 3 explicit modes:
   - `--dry-run-ram`: stages `mlv2_sd_boot_hook.so` into `/tmp_bt` and runs `LD_PRELOAD=/tmp_bt/mlv2_sd_boot_hook.so /bin/busybox true` on the real A7 III (**zero flash writes**) to confirm real-hardware ABI compatibility first.
   - `--install`: writes the 3 `/setting/mlv2_*.new` files → verifies SHA-256 read-back → atomic `mv` → writes `/etc/ld.so.preload` dead last (only after `--dry-run-ram` passes!).
   - `--uninstall`: atomically removes `/etc/ld.so.preload` first, then `/setting/mlv2_*`, and verifies clean stock flash.
2. Decide whether you want `MLV2.TAR`'s SHA-256 **hard-pinned** in `/setting/mlv2_sd_boot.sh` (maximum tamper resistance; re-run `--update-worker` if you change mods) OR read from an **`MLV2.SHA`** sidecar file on the SD card (integrity-checked against corruption while letting you update `MLV2.TAR` on the SD card without ever touching camera flash again).
