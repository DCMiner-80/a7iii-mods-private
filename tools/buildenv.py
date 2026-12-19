#!/usr/bin/env python3
"""Shared build/test environment for the Sony A7 III (ILCE-7M3 FW 4.04) mod pack.

Every external tool and firmware dump is located through an environment
variable, or through a default path inside this repo. No script reads a path
from the original author's machine. See docs/DEVELOPMENT.md for the list of
variables and what each one must point to.

Usage from a script under src/<mod>/ or variants/:

    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
    from buildenv import RE_PYTHON, BIONZ_ROOT, MOD_LD
"""
from __future__ import annotations

import os
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _path(name: str, default: pathlib.Path) -> pathlib.Path:
    value = os.environ.get(name)
    if value:
        return pathlib.Path(value).expanduser().resolve()
    return default


def _str(name: str, default: str) -> str:
    return os.environ.get(name) or default


# Python interpreter that has ziglang, pyelftools, unicorn and capstone installed.
# Default: the interpreter that runs the script.
RE_PYTHON = _str("RE_PYTHON", sys.executable)

# bionz-x-research checkout. Provides tools/native_camera/mlv2/mod_v2.ld,
# reference_layout_ilce7m3.txt and the pack_mod_v2 Python module.
BIONZ_ROOT = _path("BIONZ_ROOT", REPO_ROOT / "third_party" / "bionz-x-research")

# ZVE10-Plugin include dir (zvp_zplook_builtins.h), used by Film Sims 3D.
ZVP_BUILTINS = _path(
    "ZVP_BUILTINS",
    REPO_ROOT / "third_party" / "ZVE10-Plugin" / "include" / "zvp_zplook_builtins.h",
)

# recipe-lab-sony-pmca checkout (Recipes.java), used by gen_recipes_header.py.
RECIPES_JAVA = _path(
    "RECIPES_JAVA",
    REPO_ROOT / "third_party" / "recipe-lab-sony-pmca"
    / "src" / "com" / "voxivoid" / "recipelab" / "Recipes.java",
)

# Firmware dumps used by the Unicorn tests. They are not shipped with this repo.
FIRMWARE_DIR = _path("A7M3_FIRMWARE_DIR", REPO_ROOT / "firmware")

# QEMU emulator directory (only needed by src/sd_boot/test_sd_boot_qemu.py).
EMULATOR_DIR = _path("A7M3_EMULATOR_DIR", REPO_ROOT / "emulator")

# Optional host tools used by the menu_touch_full build.
CLANG = _str("CLANG", "/opt/homebrew/opt/llvm/bin/clang")
OBJDUMP = _str("OBJDUMP", "/opt/homebrew/opt/llvm/bin/llvm-objdump")

# Derived paths.
MOD_LD = BIONZ_ROOT / "tools/native_camera/mlv2/mod_v2.ld"
REF_LAYOUT = BIONZ_ROOT / "tools/native_camera/mlv2/reference_layout_ilce7m3.txt"
AVCAM_BIN = FIRMWARE_DIR / "av-cam.bin"
LIBBACKUP_SO = FIRMWARE_DIR / "libbackup.so"
# Real 4.04 shared libraries: the face_120p test patches their code.
LIBOBJ_SO = _path("LIBOBJ_SO", FIRMWARE_DIR / "libObj.so")
LIBSYS_SO = _path("LIBSYS_SO", FIRMWARE_DIR / "libSysDef.so")
# Real 4.04 viewUnified2.so: the tv_nag test runs against its code.
VIEWUNIFIED2_SO = _path("VIEWUNIFIED2_SO", FIRMWARE_DIR / "viewUnified2.so")
CAMCORE_DUMP_DIR = FIRMWARE_DIR / "camcore_dump"
MOV_NR_LIVE_DIR = FIRMWARE_DIR / "mov_nr_live"


def require(path: pathlib.Path, hint: str) -> pathlib.Path:
    """Stop with a clear message when an external input is missing."""
    if not pathlib.Path(path).exists():
        raise SystemExit(
            f"Missing required input: {path}\n"
            f"Hint: {hint}\n"
            f"See docs/DEVELOPMENT.md for the environment variables."
        )
    return pathlib.Path(path)


if __name__ == "__main__":
    for name in (
        "RE_PYTHON", "BIONZ_ROOT", "MOD_LD", "REF_LAYOUT", "ZVP_BUILTINS",
        "RECIPES_JAVA", "FIRMWARE_DIR", "AVCAM_BIN", "LIBBACKUP_SO",
        "LIBOBJ_SO", "LIBSYS_SO", "VIEWUNIFIED2_SO", "CAMCORE_DUMP_DIR",
        "MOV_NR_LIVE_DIR", "EMULATOR_DIR",
    ):
        value = globals()[name]
        mark = "ok" if pathlib.Path(value).exists() else "MISSING"
        print(f"{name:18s} {mark:8s} {value}")
