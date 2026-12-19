"""Run every standalone verification script in this repo under pytest.

The emulator tests are plain scripts (not pytest files), so this module runs
each one in a subprocess and fails with its output when it exits non-zero.
Cases that need firmware dumps, build output or the QEMU emulator skip when
those inputs are absent. Missing inputs are decided at collection time from
tools/buildenv.py, so `pytest -rs` shows one clear reason per skipped case.

Run:  python -m pytest -v
Env:  A7M3_FIRMWARE_DIR, A7M3_EMULATOR_DIR, BIONZ_ROOT  (see docs/DEVELOPMENT.md)
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import buildenv  # noqa: E402  (path set above)

TIMEOUT_SECONDS = 900


def _rel(*parts: str) -> pathlib.Path:
    return ROOT.joinpath(*parts)


def _show(path: pathlib.Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


UNICORN_MISSING = importlib.util.find_spec("unicorn") is None
UNICORN_REASON = "unicorn is not installed (pip install -r requirements-dev.txt)"
UNICORN_SKIP = pytest.mark.skipif(UNICORN_MISSING, reason=UNICORN_REASON)
NEEDS_FIRMWARE = pytest.mark.needs_firmware
NEEDS_EMULATOR = pytest.mark.needs_emulator


def _case(
    case_id: str,
    script: str,
    *,
    needs: tuple[pathlib.Path, ...] = (),
    args: tuple[str, ...] = (),
    env: dict[str, str] | None = None,
    markers: tuple[pytest.MarkDecorator, ...] = (),
):
    """Build one pytest parameter, skipped when a required input is absent."""
    marks = list(markers)
    missing = [p for p in needs if not p.exists()]
    if missing:
        reason = "missing input: " + ", ".join(_show(p) for p in missing)
        marks.append(pytest.mark.skipif(True, reason=reason))
    return pytest.param(
        {"script": script, "args": args, "env": env or {}},
        id=case_id,
        marks=marks,
    )


FIRMWARE = (buildenv.AVCAM_BIN, buildenv.CAMCORE_DUMP_DIR)

CASES = [
    # Self-contained tools (no firmware, no emulator).
    _case("tools-cinema-shutter-angle", "tools/cinema/test_shutter_angle.py"),
    _case("tools-lut-cube-tool", "tools/lut/test_cube_tool.py"),
    _case("usb-runner-fake-camera", "test_run_a7m3_ram_test.py"),
    # Unicorn tests that only need a built .mod from components/.
    _case(
        "recipe-lab",
        "src/recipe_lab/test_recipe_lab_unicorn.py",
        needs=(_rel("components", "RecipeLab.mod"),),
        env={"MOD_PATH": str(_rel("components", "RecipeLab.mod"))},
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "film-sims-3d",
        "src/film_sims_3d/test_film_sims_3d_unicorn.py",
        needs=(_rel("components", "FilmSims3D.mod"),),
        env={"MOD_PATH": str(_rel("components", "FilmSims3D.mod"))},
        markers=(UNICORN_SKIP,),
    ),
    # The same two mods as they ship in the recommended pack (experimental/cinema_update/).
    _case(
        "recipe-lab-experimental",
        "src/recipe_lab/test_recipe_lab_unicorn.py",
        needs=(_rel("components", "experimental", "RecipeLab.mod"),),
        env={"MOD_PATH": str(_rel("components", "experimental", "RecipeLab.mod"))},
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "film-sims-3d-experimental",
        "src/film_sims_3d/test_film_sims_3d_unicorn.py",
        needs=(_rel("components", "experimental", "FilmSims3D.mod"),),
        env={"MOD_PATH": str(_rel("components", "experimental", "FilmSims3D.mod"))},
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "menu-touch-full",
        "src/menu_touch_full/test_mtf_v2_unicorn.py",
        needs=(
            _rel("src", "menu_touch_full", "build", "MenuTouchFull.mod"),
            _rel("src", "menu_touch_full", "build", "mtf.sym"),
        ),
        args=("src/menu_touch_full/build",),
        markers=(UNICORN_SKIP,),
    ),
    # Unicorn tests that need build output from src/<mod>/build/.
    _case(
        "cinema-hud",
        "src/cinema_hud/test_cinema_hud_unicorn.py",
        needs=(
            _rel("src", "cinema_hud", "build", "CinemaHUD.mod"),
            _rel("src", "cinema_hud", "build", "symbols.json"),
        ),
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "tv-nag",
        "src/tv_nag/test_no_tv_nag_unicorn.py",
        needs=(_rel("src", "tv_nag", "build", "NoTvNag.mod"),),
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "sd-boot-hook",
        "src/sd_boot/test_sd_boot_hook_unicorn.py",
        needs=(_rel("src", "sd_boot", "build", "mlv2_sd_boot_hook.so"),),
        markers=(UNICORN_SKIP,),
    ),
    _case(
        "face-120p",
        "src/face_120p/test_face_120p_unicorn.py",
        needs=(
            _rel("src", "face_120p", "build", "Face120p.mod"),
            buildenv.LIBOBJ_SO,
            buildenv.LIBSYS_SO,
            buildenv.AVCAM_BIN,
        ),
        markers=(NEEDS_FIRMWARE, UNICORN_SKIP),
    ),
    # Unicorn tests that read the real firmware dumps.
    _case(
        "pro-422-bitrate",
        "src/pro_422_bitrate/test_pro_422_bitrate_unicorn.py",
        needs=(_rel("components", "Pro422Bitrate.mod"), *FIRMWARE),
        markers=(NEEDS_FIRMWARE, UNICORN_SKIP),
    ),
    _case(
        "sixk-2430",
        "src/sixk_2430/test_sixk_2430_unicorn.py",
        needs=(_rel("components", "Sixk2430.mod"), *FIRMWARE),
        markers=(NEEDS_FIRMWARE, UNICORN_SKIP),
    ),
    _case(
        "pro-422-advanced",
        "src/pro_422_advanced/test_pro_422_advanced_unicorn.py",
        needs=(
            _rel("src", "pro_422_advanced", "build", "Pro422Advanced.mod"),
            _rel("src", "pro_422_advanced", "build", "symbols.json"),
            *FIRMWARE,
        ),
        markers=(NEEDS_FIRMWARE, UNICORN_SKIP),
    ),
    _case(
        "movie-nr",
        "src/movie_nr/test_movie_nr_unicorn.py",
        needs=(
            _rel("components", "NRMedium.mod"),
            _rel("components", "NRStrong.mod"),
            buildenv.AVCAM_BIN,
            buildenv.MOV_NR_LIVE_DIR,
        ),
        markers=(NEEDS_FIRMWARE, UNICORN_SKIP),
    ),
    # Needs the QEMU sony-a7m3 emulator and the SD-boot build output.
    _case(
        "sd-boot-qemu",
        "src/sd_boot/test_sd_boot_qemu.py",
        needs=(
            buildenv.EMULATOR_DIR,
            _rel("src", "sd_boot", "build", "mlv2_sd_boot_hook.so"),
            buildenv.BIONZ_ROOT,
        ),
        markers=(NEEDS_EMULATOR,),
    ),
]


@pytest.mark.parametrize("case", CASES)
def test_script(case: dict) -> None:
    """Run one verification script and fail with its output when it fails."""
    script = case["script"]
    path = ROOT / script
    assert path.is_file(), f"missing test script: {script}"

    env = os.environ.copy()
    env.update(case["env"])
    pythonpath = [str(ROOT), str(ROOT / "tools")]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)

    try:
        result = subprocess.run(
            [sys.executable, str(path), *case["args"]],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"{script} did not finish in {TIMEOUT_SECONDS} s")

    if result.returncode != 0:
        pytest.fail(
            f"{script} exited with {result.returncode}\n"
            f"--- stdout (last 8000 chars) ---\n{result.stdout[-8000:]}\n"
            f"--- stderr (last 8000 chars) ---\n{result.stderr[-8000:]}"
        )
