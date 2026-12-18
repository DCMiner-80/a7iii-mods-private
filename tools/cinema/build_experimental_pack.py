#!/usr/bin/env python3
"""Build the EXPERIMENTAL Cinema Update pack into experimental/cinema_update/ (production files are never written).

Mods: the production pack minus Pro422Bitrate.mod (replaced by Pro422Advanced.mod, which patches the same rows),
plus CinemaHUD.mod. Reuses build_custom_pack.py's validation and USTAR writer, then checks:
  - every .mod validates (SMOD v2 header, FNV, RLC1)
  - no two mods hook the same address, at most 16 mods (core MAX_MODS)
  - Pro422Bitrate and Pro422Advanced are never packed together
  - production MLV2.TAR / libJit.so / manifest.json hashes are unchanged before and after
Outputs: MLV2.TAR, libJit.so, manifest.json, run_a7m3_ram_test.py (copy with these pins), BUILD_INFO.txt.
"""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import build_custom_pack as bcp  # noqa: E402

OUT = ROOT / "experimental" / "cinema_update"
EXP = ROOT / "components" / "experimental"
MAX_MODS = 16
ORDER = ["Pro422Advanced.mod", "CinemaHUD.mod", "Face120p.mod", "FilmSims3D.mod", "RecipeLab.mod",
         "ArriCurves.mod", "MenuTouchFull.mod", "NoTvNag.mod", "Sixk2430.mod", "ModsTabLook.mod"]
EXCLUDE = {"Pro422Bitrate.mod"}
PROD = ["MLV2.TAR", "libJit.so", "manifest.json", "run_a7m3_ram_test.py"]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def hooks(raw):
    n = struct.unpack_from("<I", raw, 64)[0]
    return [struct.unpack_from("<I", raw, 68 + i * 40)[0] for i in range(n)]


def main():
    before = {f: sha((ROOT / f).read_bytes()) for f in PROD}
    paths = []
    for name in ORDER:
        p = EXP / name if (EXP / name).is_file() else ROOT / "components" / name
        if not p.is_file():
            raise SystemExit(f"missing {name}")
        paths.append(p)
    extra = sorted(p for p in (ROOT / "components").glob("*.mod") if p.name not in ORDER and p.name not in EXCLUDE)
    paths += extra
    names = [p.name for p in paths]
    assert not (set(names) & EXCLUDE), "Pro422Bitrate must not be packed with Pro422Advanced"
    assert len(names) == len(set(names)) and len(names) <= MAX_MODS, names

    entries = [(n, (ROOT / "components" / n).read_bytes(), m) for n, m in bcp.CORE_ORDER]
    infos, seen = [], {}
    for p in paths:
        info = bcp.verify_smod_v2(p)
        raw = p.read_bytes()
        for h in hooks(raw):
            if h in seen:
                raise SystemExit(f"hook conflict at {h:#x}: {seen[h]} and {p.name}")
            seen[h] = p.name
        info["hook_addrs"] = [f"0x{h:08x}" for h in hooks(raw)]
        infos.append(info)
        entries.append((p.name, raw, 0o644))
    tar = bcp.pack_ustar(entries)
    tsha = sha(tar)
    tpl = (ROOT / "components" / "template_libJit.so").read_bytes()
    old = bcp.ORIG_TAR_SHA256.encode()
    assert tpl.count(old) == 1
    lj = tpl.replace(old, tsha.encode(), 1)
    diffs = [i for i in range(len(tpl)) if tpl[i] != lj[i]]
    assert len(lj) == len(tpl) and len(diffs) <= 64 and max(diffs) - min(diffs) < 64

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "MLV2.TAR").write_bytes(tar)
    (OUT / "libJit.so").write_bytes(lj)
    files = {"MLV2.TAR": {"bytes": len(tar), "sha256": tsha}, "libJit.so": {"bytes": len(lj), "sha256": sha(lj)}}
    for i in infos:
        files[i["file"]] = {"display_name": i["display_name"], "bytes": i["bytes"], "sha256": i["sha256"]}
    (OUT / "manifest.json").write_text(json.dumps({
        "target": "ILCE-7M3", "firmware": "4.04", "version": "cinema-update-experimental",
        "stable": False, "files": files}, indent=2) + "\n")
    runner = (ROOT / "run_a7m3_ram_test.py").read_text()
    pin = ("PINNED_FILES = {\n" f'    "MLV2.TAR": (\n        {len(tar)},\n        "{tsha}",\n    ),\n'
           f'    "libJit.so": (\n        {len(lj)},\n        "{sha(lj)}",\n    ),\n' "}")
    runner, n = re.subn(r"PINNED_FILES = \{.*?\n\}", pin, runner, count=1, flags=re.S)
    assert n == 1
    anchor = '    "/tmp_bt/mods/sixk_2430.log",\n'
    assert runner.count(anchor) == 1
    runner = runner.replace(anchor, anchor + '    "/tmp_bt/mods/cinema_hud.log",\n'
                                              '    "/tmp_bt/mods/pro_422_advanced.log",\n'
                                              '    "/tmp_bt/mods/face_120p.log",\n')
    (OUT / "run_a7m3_ram_test.py").write_text(runner)
    (OUT / "BUILD_INFO.txt").write_text(
        "EXPERIMENTAL Cinema Update pack (branch cinema-update). Not a stable release.\n"
        f"MLV2.TAR  {len(tar)} B  {tsha}\nlibJit.so {len(lj)} B  {sha(lj)}\n"
        + "".join(f"  {i['file']:22s} {i['display_name']:20s} {i['bytes']:6d} B  hooks {i['hook_addrs']}\n"
                  for i in infos))
    after = {f: sha((ROOT / f).read_bytes()) for f in PROD}
    assert before == after, "production files changed!"
    print((OUT / "BUILD_INFO.txt").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
