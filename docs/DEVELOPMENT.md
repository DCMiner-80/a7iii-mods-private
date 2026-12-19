# Development setup

This page tells you what to install and how to build, test and pack the mods on
a machine other than the original author's Mac. Every external path is resolved
by [`tools/buildenv.py`](../tools/buildenv.py), so nothing is hardcoded.

## 1. What you need

| Item | Why | Notes |
|---|---|---|
| Python 3.11+ | runs the build and test scripts | `python3 -V` |
| A Python env with the build tools | compiles the mods | see step 2 |
| `bionz-x-research` checkout | linker script `mod_v2.ld`, reference layout, `pack_mod_v2` | MIT, from ivica00 |
| Firmware dumps | several Unicorn tests | **not** shipped here; see step 4 |
| QEMU emulator build | only for `src/sd_boot/test_sd_boot_qemu.py` | optional |

`ziglang` gives you the compiler and linker. The build uses
`-target thumb-linux-gnueabi -mcpu=cortex_a5 -mthumb -mfloat-abi=softfp`.
Do **not** add `-mno-movt` or use `--target=thumbv7-linux-gnueabi` for the C
mods; only `menu_touch_full` uses `-mno-movt`, with clang.

## 2. Install the Python env

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
export RE_PYTHON="$PWD/.venv/bin/python"
```

`RE_PYTHON` must point to the interpreter that has `ziglang`, `pyelftools`,
`unicorn` and `capstone`. If you do not set it, the scripts use the interpreter
that runs them.

## 3. Get `bionz-x-research`

```bash
mkdir -p third_party
git clone https://github.com/ivica00/bionz-x-research third_party/bionz-x-research
export BIONZ_ROOT="$PWD/third_party/bionz-x-research"
```

The build needs `$BIONZ_ROOT/tools/native_camera/mlv2/mod_v2.ld` and
`reference_layout_ilce7m3.txt`, and it runs
`python -m tools.research.pack_mod_v2` from `$BIONZ_ROOT`.

For Film Sims 3D and Recipe Lab header regeneration you also need these two
upstream trees:

```bash
git clone https://github.com/nolan2628/ZVE10-Plugin third_party/ZVE10-Plugin
git clone https://github.com/voxivoid/recipe-lab-sony-pmca third_party/recipe-lab-sony-pmca
```

`zvp_zplook_builtins.h` is only read when `src/film_sims_3d/zvp_zplook_default_only.h`
does not exist. `Recipes.java` is only read when you regenerate
`recipe_lab_data.h`.

## 4. Firmware dumps for the tests

The Unicorn tests compare the mod writes against real A7 III 4.04 memory. Put
the dumps in one directory and point `A7M3_FIRMWARE_DIR` at it:

```
$A7M3_FIRMWARE_DIR/
├── av-cam.bin                 # from the 4.04 firmware image
├── viewUnified2.so            # from the 4.04 firmware image (tv_nag test)
├── libObj.so                  # from the 4.04 firmware image (face_120p test)
├── libSysDef.so               # from the 4.04 firmware image (face_120p test)
├── camcore_dump/              # mem_rt_t14_0x64200000.bin, mem_rt_t10_..., mem_rt_t18_...,
│                              # mem_rt_t40_..., mem_rt_t1c_..., mem_rt_t44_...
└── mov_nr_live/m3og_result.txt
```

The tests that need these dumps are marked in `tests/test_scripts.py` and in
`build_all.py`. They **skip** with a clear message when the dumps are absent;
they never pass silently.

## 5. Environment variables

| Variable | What it must point to | Default | Used by |
|---|---|---|---|
| `RE_PYTHON` | python with ziglang + pyelftools + unicorn + capstone | the running interpreter | every build and test script |
| `BIONZ_ROOT` | bionz-x-research checkout | `third_party/bionz-x-research` | all `build_*.py` except `sd_boot` and `build_liro_hook.py` |
| `MOD_LD` (derived) | `$BIONZ_ROOT/tools/native_camera/mlv2/mod_v2.ld` | — | link step of every `.mod` |
| `REF_LAYOUT` (derived) | `$BIONZ_ROOT/tools/native_camera/mlv2/reference_layout_ilce7m3.txt` | — | `recipe_lab`, `film_sims_3d`, `menu_touch_full`, `pro_422_advanced`, `cinema_hud` |
| `ZVP_BUILTINS` | `ZVE10-Plugin/include/zvp_zplook_builtins.h` | `third_party/ZVE10-Plugin/include/zvp_zplook_builtins.h` | `build_film_sims_3d.py` |
| `RECIPES_JAVA` | `recipe-lab-sony-pmca/src/com/voxivoid/recipelab/Recipes.java` | `third_party/recipe-lab-sony-pmca/...` | `gen_recipes_header.py` |
| `A7M3_FIRMWARE_DIR` | directory with the dump layout above | `firmware/` | `AVCAM_BIN`, `CAMCORE_DUMP_DIR`, `MOV_NR_LIVE_DIR` |
| `AVCAM_BIN` (derived) | `$A7M3_FIRMWARE_DIR/av-cam.bin` | — | pro_422_*, sixk_2430, movie_nr tests |
| `CAMCORE_DUMP_DIR` (derived) | `$A7M3_FIRMWARE_DIR/camcore_dump` | — | pro_422_*, sixk_2430 tests |
| `VIEWUNIFIED2_SO` | real 4.04 `viewUnified2.so` | `$A7M3_FIRMWARE_DIR/viewUnified2.so` | `test_no_tv_nag_unicorn.py` |
| `LIBOBJ_SO` | real 4.04 `libObj.so` | `$A7M3_FIRMWARE_DIR/libObj.so` | `test_face_120p_unicorn.py` |
| `LIBSYS_SO` | real 4.04 `libSysDef.so` | `$A7M3_FIRMWARE_DIR/libSysDef.so` | `test_face_120p_unicorn.py` |
| `MOV_NR_LIVE_DIR` (derived) | `$A7M3_FIRMWARE_DIR/mov_nr_live` (`m3og_result.txt` inside) | — | `test_movie_nr_unicorn.py` |
| `A7M3_EMULATOR_DIR` | QEMU emulator directory | `emulator/` | `src/sd_boot/test_sd_boot_qemu.py` |
| `CLANG` | clang with `-mno-movt` support | `/opt/homebrew/opt/llvm/bin/clang` | `build_menu_touch_full.py` |
| `OBJDUMP` | matching `llvm-objdump` | `/opt/homebrew/opt/llvm/bin/llvm-objdump` | `build_menu_touch_full.py` |
| `MOD_PATH` | a specific `.mod` under test | `components/<Mod>.mod` | `test_recipe_lab_unicorn.py`, `test_film_sims_3d_unicorn.py` |

Check what your machine resolves:

```bash
make env          # or: python3 tools/buildenv.py
```

## 6. Build, test, pack

```bash
make build        # python3 build_all.py --build
make test         # python3 -m pytest
make pack         # python3 build_all.py --pack
make all          # build, test, pack
```

`build_all.py` also runs the tests as scripts:

```bash
python3 build_all.py --build --test --keep-going
python3 build_all.py --build --only pro_422_bitrate
```

Build order matters. `build_liro_hook.py` runs before `build_film_sims_3d.py`,
`cinema_hud` and `face_120p` install into `components/experimental/`,
and `sd_boot/build_sd_boot.py` stamps the SHA-256 of the packed `MLV2.TAR`,
so pack before you rebuild `sd_boot`.

A missing external input stops the step with the name of the variable to set.
It is never skipped without a message.

## 7. Where the outputs go

| Output | Path |
|---|---|
| production `.mod` files | `components/*.mod` |
| experimental `.mod` files | `components/experimental/` |
| intermediates | `src/<mod>/build/`, `src/film_sims_3d/build_liro/` |
| the pack | `MLV2.TAR` + `libJit.so` at the repo root |
| pack hashes | `manifest.json` and the pins in `run_a7m3_ram_test.py` (both written by `build_custom_pack.py`) |

## 8. Safety rules that the build does not enforce

- Never load a pack on a model or firmware other than `ILCE-7M3` 4.04.
- Keep the mods 100% RAM-only. Do not write `/setting`, `/etc/ld.so.preload`,
  `Backup.bin`, `/system` or `/usr`.
- Test on a non-critical shoot first, with a charged battery.
