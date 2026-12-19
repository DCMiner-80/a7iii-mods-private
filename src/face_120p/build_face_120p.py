#!/usr/bin/env python3
"""Build Face120p.mod ("Face Track 120p", SMOD v2, 0 hooks) for Sony A7 III (ILCE-7M3 FW 4.04)."""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
from elftools.elf.elffile import ELFFile

HERE = pathlib.Path(__file__).resolve().parent
CUSTOM_ROOT = HERE.parents[1]
OUT_DIR = HERE / "build"
EXP_DIR = CUSTOM_ROOT / "components" / "experimental"

sys.path.insert(0, str(CUSTOM_ROOT / "tools"))
from buildenv import RE_PYTHON, BIONZ_ROOT, MOD_LD, require  # noqa: E402
BAD_RELOCS = {2, 24, 25, 26, 27, 21, 22, 38}
BSS = 64


def run(cmd, cwd=None):
    print("+", " ".join(str(c) for c in cmd))
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr, file=sys.stderr)
        sys.exit(r.returncode)
    return r.stdout


def check_relocs(obj):
    with obj.open("rb") as f:
        for sec in ELFFile(f).iter_sections():
            if sec["sh_type"] == "SHT_REL":
                for rel in sec.iter_relocations():
                    if rel["r_info_type"] in BAD_RELOCS:
                        raise SystemExit(f"FAIL: forbidden relocation type {rel['r_info_type']} in {obj.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-install", action="store_true", help="build only; do not copy to components/experimental/")
    a = ap.parse_args()
    require(MOD_LD, "set BIONZ_ROOT to a bionz-x-research checkout (it holds tools/native_camera/mlv2/mod_v2.ld)")
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)
    cc = [RE_PYTHON, "-m", "ziglang", "cc", "-target", "thumb-linux-gnueabi", "-mthumb", "-mcpu=cortex_a5",
          "-mfloat-abi=softfp", "-mfpu=vfpv4-d16", "-Os", "-ffreestanding", "-fno-builtin", "-nostdlib",
          "-fno-stack-protector", "-fomit-frame-pointer", "-Wall", "-Wextra", "-Werror", "-fpie",
          "-fvisibility=hidden"]
    obj_c = OUT_DIR / "face_120p.o"
    elf_out = OUT_DIR / "face_120p.elf"
    mod_out = OUT_DIR / "Face120p.mod"
    run(cc + ["-c", str(HERE / "face_120p.c"), "-o", str(obj_c)])
    check_relocs(obj_c)
    run([RE_PYTHON, "-m", "ziglang", "ld.lld", "--build-id=none", "-T", str(MOD_LD), str(obj_c), "-o", str(elf_out)])
    meta = json.loads(run([
        RE_PYTHON, "-m", "tools.research.pack_mod_v2",
        "--elf", str(elf_out), "--name", "Face Track 120p",
        "--on", "f120_life", "--off", "f120_life", "--bss", str(BSS),
        "--out", str(mod_out),
    ], cwd=BIONZ_ROOT))
    print(json.dumps({k: meta[k] for k in ("name", "size", "sha256", "hooks")}, indent=2))
    if not a.no_install:
        EXP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mod_out, EXP_DIR / "Face120p.mod")
        print("installed", EXP_DIR / "Face120p.mod")


if __name__ == "__main__":
    main()
