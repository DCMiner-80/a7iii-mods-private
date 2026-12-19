#!/usr/bin/env python3
"""Rebuild, test and repack the A7 III mod pack from one command.

Examples:
    python3 build_all.py                     # build every .mod, then repack MLV2.TAR
    python3 build_all.py --build --test --pack
    python3 build_all.py --test --keep-going
    python3 build_all.py --build --only pro_422_bitrate

External inputs (toolchain, linker script, firmware dumps) are found through
tools/buildenv.py. Set the environment variables described in
docs/DEVELOPMENT.md before the first run on a new machine.
"""
from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
import buildenv  # noqa: E402

# Build order matters: the LIRO hook blob must exist before FilmSims3D.mod
# links it, and sd_boot stamps the SHA-256 of the packed MLV2.TAR.
# (name, script, output description, external inputs required, script args)
BUILD_STEPS = [
    ("film_sims_3d/liro", "src/film_sims_3d/build_liro_hook.py", "LIRO 3D LUT hook blob", (), ()),
    ("pro_422_bitrate", "src/pro_422_bitrate/build_pro_422_bitrate.py", "Pro422Bitrate.mod", ("MOD_LD",), ()),
    ("pro_422_advanced", "src/pro_422_advanced/build_pro_422_advanced.py", "Pro422Advanced.mod (experimental)", ("MOD_LD",), ()),
    ("cinema_hud", "src/cinema_hud/build_cinema_hud.py", "CinemaHUD.mod (experimental)", ("MOD_LD",), ("--install",)),
    ("face_120p", "src/face_120p/build_face_120p.py", "Face120p.mod (experimental)", ("MOD_LD",), ()),
    ("film_sims_3d", "src/film_sims_3d/build_film_sims_3d.py", "FilmSims3D.mod", ("MOD_LD", "ZVP_BUILTINS"), ()),
    ("menu_touch_full", "src/menu_touch_full/build_menu_touch_full.py", "MenuTouchFull.mod", ("MOD_LD", "CLANG"), ()),
    ("movie_nr", "src/movie_nr/build_movie_nr.py", "MovieNR mods", ("MOD_LD",), ()),
    ("recipe_lab", "src/recipe_lab/gen_recipes_header.py", "recipe_lab_data.h", ("RECIPES_JAVA",), ()),
    ("recipe_lab", "src/recipe_lab/build_recipe_lab.py", "RecipeLab.mod", ("MOD_LD",), ()),
    ("sixk_2430", "src/sixk_2430/build_sixk_2430.py", "Sixk2430.mod", ("MOD_LD",), ()),
    ("tv_nag", "src/tv_nag/build_no_tv_nag.py", "NoTvNag.mod", ("MOD_LD",), ()),
    ("sd_boot", "src/sd_boot/build_sd_boot.py", "SD-boot companion", ("RE_PYTHON",), ()),
]

# (script, external inputs required, build artefacts required, extra args, needs unicorn)
TEST_STEPS = [
    ("src/tv_nag/test_no_tv_nag_unicorn.py", ("VIEWUNIFIED2_SO",), ("src/tv_nag/build/NoTvNag.mod",), (), True),
    ("src/pro_422_bitrate/test_pro_422_bitrate_unicorn.py", ("AVCAM_BIN", "CAMCORE_DUMP_DIR"), ("components/Pro422Bitrate.mod",), (), True),
    ("src/pro_422_advanced/test_pro_422_advanced_unicorn.py", ("AVCAM_BIN", "CAMCORE_DUMP_DIR"), ("src/pro_422_advanced/build/Pro422Advanced.mod", "src/pro_422_advanced/build/symbols.json"), (), True),
    ("src/sixk_2430/test_sixk_2430_unicorn.py", ("AVCAM_BIN", "CAMCORE_DUMP_DIR"), ("components/Sixk2430.mod",), (), True),
    ("src/movie_nr/test_movie_nr_unicorn.py", ("AVCAM_BIN", "MOV_NR_LIVE_DIR"), ("components/NRMedium.mod", "components/NRStrong.mod"), (), True),
    ("src/cinema_hud/test_cinema_hud_unicorn.py", (), ("src/cinema_hud/build/CinemaHUD.mod", "src/cinema_hud/build/symbols.json"), (), True),
    ("src/face_120p/test_face_120p_unicorn.py", ("LIBOBJ_SO", "LIBSYS_SO", "AVCAM_BIN"), ("src/face_120p/build/Face120p.mod",), (), True),
    ("src/recipe_lab/test_recipe_lab_unicorn.py", (), ("components/RecipeLab.mod",), (), True),
    # prev_kit_*.bin is a captured kit image the FS3D test compares against. No build step
    # writes it and it is gitignored, so the test SKIPs (loudly) until it is restored.
    ("src/film_sims_3d/test_film_sims_3d_unicorn.py", (), ("components/FilmSims3D.mod", "src/film_sims_3d/build_liro/prev_kit_2207c9f6.bin"), (), True),
    ("src/menu_touch_full/test_mtf_v2_unicorn.py", (), ("src/menu_touch_full/build/MenuTouchFull.mod", "src/menu_touch_full/build/mtf.sym"), ("src/menu_touch_full/build",), True),
    ("src/sd_boot/test_sd_boot_hook_unicorn.py", (), ("src/sd_boot/build/mlv2_sd_boot_hook.so",), (), True),
    ("src/sd_boot/test_sd_boot_qemu.py", ("EMULATOR_DIR",), ("src/sd_boot/build/mlv2_sd_boot_hook.so",), (), False),
    ("tools/cinema/test_shutter_angle.py", (), (), (), False),
    ("tools/lut/test_cube_tool.py", (), (), (), False),
    ("test_run_a7m3_ram_test.py", (), ("MLV2.TAR", "libJit.so"), (), False),
]

EMU_MODULES = ("unicorn", "capstone", "elftools")


def _emu_python_problem() -> str | None:
    """Check that RE_PYTHON can import the emulator packages the tests need."""
    probe = subprocess.run(
        [buildenv.RE_PYTHON, "-c", f"import {', '.join(EMU_MODULES)}"],
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        return None
    missing = [m for m in EMU_MODULES if m not in probe.stderr and f"No module named '{m}'" in probe.stderr] or EMU_MODULES
    return f"RE_PYTHON={buildenv.RE_PYTHON} cannot import {', '.join(missing)}"


def _resolve(attr: str) -> pathlib.Path:
    return pathlib.Path(getattr(buildenv, attr))


def _check_inputs(attrs: tuple[str, ...]) -> list[str]:
    """Return a list of human-readable problems for missing external inputs."""
    problems = []
    for attr in attrs:
        if attr == "CLANG":
            import shutil

            if shutil.which(buildenv.CLANG) is None and not pathlib.Path(buildenv.CLANG).exists():
                problems.append(f"{attr}={buildenv.CLANG} not found")
            continue
        path = _resolve(attr)
        if not path.exists():
            problems.append(f"{attr}={path} missing")
    return problems


def _check_artifacts(rel_paths: tuple[str, ...]) -> list[str]:
    return [f"{p} missing (run --build)" for p in rel_paths if not (REPO_ROOT / p).exists()]


def _run(cmd: list[str], label: str) -> tuple[bool, float]:
    started = time.time()
    print(f"\n=== {label} ===")
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    result = subprocess.run(cmd, cwd=REPO_ROOT)
    return result.returncode == 0, time.time() - started


def run_build(only: str | None, keep_going: bool) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    failed = False
    for name, script, desc, inputs, args in BUILD_STEPS:
        if only and only not in (name, pathlib.Path(script).parent.name):
            continue
        if failed and not keep_going:
            rows.append((name, desc, "SKIP (earlier failure)"))
            continue
        problems = _check_inputs(inputs)
        if problems:
            rows.append((name, desc, "FAIL: " + "; ".join(problems)))
            failed = True
            continue
        ok, secs = _run([buildenv.RE_PYTHON, script, *args], f"build {name} ({desc})")
        rows.append((name, desc, f"{'OK' if ok else 'FAIL'} ({secs:.1f}s)"))
        failed = failed or not ok
    return rows


def run_tests(keep_going: bool) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    failed = False
    emu_problem = _emu_python_problem()
    for script, inputs, artifacts, extra_args, needs_emu in TEST_STEPS:
        label = pathlib.Path(script).name
        if failed and not keep_going:
            rows.append((label, "", "SKIP (earlier failure)"))
            continue
        problems = _check_inputs(inputs) + _check_artifacts(artifacts)
        if needs_emu and emu_problem:
            problems.append(emu_problem)
        if problems:
            rows.append((label, "", "SKIP: " + "; ".join(problems)))
            continue
        ok, secs = _run([buildenv.RE_PYTHON, script, *extra_args], f"test {label}")
        rows.append((label, "", f"{'PASS' if ok else 'FAIL'} ({secs:.1f}s)"))
        failed = failed or not ok
    return rows


def run_pack() -> list[tuple[str, str, str]]:
    ok, secs = _run([sys.executable, "build_custom_pack.py"], "pack MLV2.TAR + libJit.so")
    return [("pack", "build_custom_pack.py", f"{'OK' if ok else 'FAIL'} ({secs:.1f}s)")]


def print_summary(title: str, rows: list[tuple[str, str, str]]) -> bool:
    if not rows:
        return True
    print(f"\n=== {title} ===")
    width = max(len(r[0]) for r in rows)
    for name, desc, status in rows:
        detail = f"  {desc}" if desc and status.startswith(("OK", "FAIL")) else ""
        print(f"  {name:<{width}}  {status}{detail}")
    return all(not status.startswith("FAIL") for _n, _d, status in rows)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Rebuild, test and repack the A7 III mod pack.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="External paths come from tools/buildenv.py (see docs/DEVELOPMENT.md).",
    )
    ap.add_argument("--build", action="store_true", help="rebuild every .mod")
    ap.add_argument("--test", action="store_true", help="run every Unicorn/QEMU test")
    ap.add_argument("--pack", action="store_true", help="repack MLV2.TAR and libJit.so")
    ap.add_argument("--only", metavar="NAME", help="limit --build to one mod directory (e.g. pro_422_bitrate)")
    ap.add_argument("--keep-going", action="store_true", help="continue after a step fails")
    args = ap.parse_args()

    if not (args.build or args.test or args.pack):
        args.build = args.pack = True

    print(f"repo:        {REPO_ROOT}")
    print(f"RE_PYTHON:   {buildenv.RE_PYTHON}")
    print(f"BIONZ_ROOT:  {buildenv.BIONZ_ROOT}")
    print(f"FIRMWARE:    {buildenv.FIRMWARE_DIR}")

    ok = True
    if args.build:
        ok &= print_summary("build summary", run_build(args.only, args.keep_going))
    if args.test:
        ok &= print_summary("test summary", run_tests(args.keep_going))
    if args.pack:
        ok &= print_summary("pack summary", run_pack())

    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
