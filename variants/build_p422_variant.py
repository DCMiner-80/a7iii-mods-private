#!/usr/bin/env python3
"""Build a Pro 422 Bitrate 4K-rate VARIANT pack into variants/<name>/ WITHOUT touching the main pack.

Usage:  re_venv/bin/python3 variants/build_p422_variant.py --4k-rate 200
Steps:
  1. Snapshot every file the normal build rewrites (main pack, manifest, runner, Pro422Bitrate.mod, p422_blocks.h,
     mlv2_ram_launch.sh).
  2. Regenerate p422_blocks.h with the chosen 4K 24p/30p rate, compile Pro422Bitrate.mod, run the 11 Unicorn checks.
  3. Run build_custom_pack.py + test_run_a7m3_ram_test.py, copy MLV2.TAR / libJit.so / manifest.json /
     run_a7m3_ram_test.py / Pro422Bitrate.mod into variants/p422_4k<rate>/.
  4. Restore every snapshotted file byte-for-byte and verify the main pack hashes are unchanged.
"""
import argparse
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = "/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/research/tools/re_venv/bin/python3"
P422 = ROOT / "src" / "pro_422_bitrate"
SNAP = [
    ROOT / "MLV2.TAR", ROOT / "libJit.so", ROOT / "manifest.json", ROOT / "run_a7m3_ram_test.py",
    ROOT / "components" / "Pro422Bitrate.mod", ROOT / "components" / "mlv2_ram_launch.sh",
    P422 / "p422_blocks.h",
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd, cwd=None):
    print("+", " ".join(map(str, cmd)))
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    print(r.stdout.rstrip())
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise SystemExit(f"FAILED: {cmd}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--4k-rate", dest="rate", type=int, choices=(200, 240), required=True)
    a = ap.parse_args()
    out = ROOT / "variants" / f"p422_4k{a.rate}"
    out.mkdir(parents=True, exist_ok=True)

    snap = {p: p.read_bytes() for p in SNAP if p.is_file()}
    before = {p.name: sha(p) for p in snap}
    try:
        run([PY, str(P422 / "gen_v7h_table.py"), "--4k-rate", str(a.rate)], cwd=P422)
        run([PY, str(P422 / "build_pro_422_bitrate.py")], cwd=P422)
        run([PY, str(P422 / "test_pro_422_bitrate_unicorn.py")], cwd=P422)
        run([PY, str(ROOT / "build_custom_pack.py")], cwd=ROOT)
        run([PY, str(ROOT / "test_run_a7m3_ram_test.py")], cwd=ROOT)
        for name in ("MLV2.TAR", "libJit.so", "manifest.json", "run_a7m3_ram_test.py"):
            shutil.copy2(ROOT / name, out / name)
        shutil.copy2(ROOT / "components" / "Pro422Bitrate.mod", out / "Pro422Bitrate.mod")
        shutil.copy2(P422 / "p422_blocks.h", out / "p422_blocks.h")
    finally:
        for p, data in snap.items():
            p.write_bytes(data)
    after = {p.name: sha(p) for p in snap}
    assert before == after, "Main pack restore FAILED"
    print(f"\nMain pack restored byte-for-byte (MLV2.TAR {after['MLV2.TAR'][:8]}…).")
    print(f"Variant written to {out}:")
    for f in sorted(out.iterdir()):
        print(f"  {f.name:24s} {f.stat().st_size:7d} B  sha256={sha(f)}")


if __name__ == "__main__":
    main()
