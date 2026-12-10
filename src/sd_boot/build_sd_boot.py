#!/usr/bin/env python3
"""Build and audit the ILCE-7M3 FW 4.04 SD-boot companion (offline, RAM-only mods on SD).

Outputs under src/sd_boot/build/:
  - mlv2_sd_boot_hook.so   (-nostdlib, 0 DT_NEEDED, 0 undefined syms, 0 VFP/NEON)
  - mlv2_card_read.elf     (-nostdlib -static, 0 VFP/NEON)
  - mlv2_sd_boot.sh        (sd_boot_ilce7m3.sh pinned to current MLV2.TAR SHA-256)
  - sd_boot_manifest.json  (exact sizes & SHA-256 digests)
"""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
from elftools.elf.elffile import ELFFile

HERE = pathlib.Path(__file__).resolve().parent
PACK_ROOT = HERE.parents[1]
OUT = HERE / "build"
RE_PYTHON = "/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/research/tools/re_venv/bin/python"


def run(cmd):
    print("+", " ".join(str(c) for c in cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr, file=sys.stderr)
        sys.exit(r.returncode)
    return r.stdout


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def audit_elf(path: pathlib.Path, *, expect_shared: bool):
    with path.open("rb") as f:
        elf = ELFFile(f)
        etype = elf["e_type"]
        if expect_shared:
            assert etype == "ET_DYN", f"{path.name}: expected ET_DYN, got {etype}"
        else:
            assert etype == "ET_EXEC", f"{path.name}: expected ET_EXEC, got {etype}"

        needed = []
        has_init_array = False
        for sec in elf.iter_sections():
            if sec["sh_type"] == "SHT_DYNAMIC":
                for tag in sec.iter_tags():
                    if tag.entry.d_tag == "DT_NEEDED":
                        needed.append(tag.needed)
                    if tag.entry.d_tag == "DT_INIT_ARRAY":
                        has_init_array = True
            if sec["sh_type"] == "SHT_DYNSYM":
                for sym in sec.iter_symbols():
                    if sym["st_shndx"] == "SHN_UNDEF" and sym.name:
                        raise SystemExit(f"FAIL: undefined symbol {sym.name} in {path.name}")

        assert not needed, f"FAIL: {path.name} has DT_NEEDED={needed}"
        if expect_shared:
            assert has_init_array, f"FAIL: {path.name} missing DT_INIT_ARRAY constructor!"

    # Check zero NEON/VFP instructions via capstone
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    with path.open("rb") as f:
        elf = ELFFile(f)
        text = elf.get_section_by_name(".text")
        assert text is not None
        bad = []
        for ins in md.disasm(text.data(), text["sh_addr"]):
            if ins.mnemonic.startswith(("v", "f")):
                bad.append(f"{ins.address:#x}: {ins.mnemonic} {ins.op_str}")
        assert not bad, f"FAIL: VFP/NEON instructions in {path.name}: {bad[:5]}"
    print(f"  AUDIT OK: {path.name} ({path.stat().st_size} B, 0 DT_NEEDED, 0 undef, 0 VFP/NEON)")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    tar_path = PACK_ROOT / "MLV2.TAR"
    assert tar_path.is_file(), f"Missing {tar_path}"
    tar_sha = sha256_file(tar_path)

    # 1. Build mlv2_sd_boot_hook.so (soft-float, -nostdlib, zero libc imports)
    hook_so = OUT / "mlv2_sd_boot_hook.so"
    run([
        RE_PYTHON, "-m", "ziglang", "cc",
        "-target", "arm-linux-gnueabi",
        "-marm", "-mcpu=cortex_a5", "-mfloat-abi=soft", "-mfpu=none",
        "-O2", "-ffreestanding", "-fno-builtin", "-nostdlib",
        "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
        "-DMLV2_TARGET_ILCE6400A=1",
        "-Wl,-soname,mlv2_sd_boot_hook.so,-Bsymbolic,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096,--hash-style=both,-s",
        str(HERE / "sd_boot_hook.c"),
        "-o", str(hook_so),
    ])
    audit_elf(hook_so, expect_shared=True)

    # 2. Build mlv2_card_read.elf (soft-float static musl, 0 DT_NEEDED, 0 VFP/NEON)
    reader_elf = OUT / "mlv2_card_read.elf"
    run([
        RE_PYTHON, "-m", "ziglang", "cc",
        "-target", "arm-linux-musleabi",
        "-marm", "-mcpu=cortex_a5", "-mfloat-abi=soft", "-mfpu=none",
        "-O2", "-static",
        "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-Wall", "-Wextra", "-Werror",
        "-Wl,--build-id=none,-z,max-page-size=4096,-s",
        str(HERE / "card_read.c"),
        "-o", str(reader_elf),
    ])
    audit_elf(reader_elf, expect_shared=False)

    # 3. Stamp MLV2.TAR SHA-256 into mlv2_sd_boot.sh
    worker_src = (HERE / "sd_boot_ilce7m3.sh").read_text()
    lines = worker_src.splitlines(keepends=True)
    assert lines[0].startswith("#!/bin/sh")
    stamped = lines[0] + f'set -- "{tar_sha}"\n' + "".join(lines[1:])
    worker_sh = OUT / "mlv2_sd_boot.sh"
    worker_sh.write_text(stamped)
    worker_sh.chmod(0o755)

    manifest = {
        "target": "ILCE-7M3",
        "firmware": "4.04",
        "mlv2_tar_sha256": tar_sha,
        "mlv2_tar_bytes": tar_path.stat().st_size,
        "files": {
            "mlv2_sd_boot_hook.so": {"bytes": hook_so.stat().st_size, "sha256": sha256_file(hook_so)},
            "mlv2_card_read.elf":   {"bytes": reader_elf.stat().st_size, "sha256": sha256_file(reader_elf)},
            "mlv2_sd_boot.sh":      {"bytes": worker_sh.stat().st_size, "sha256": sha256_file(worker_sh)},
        },
    }
    (OUT / "sd_boot_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("\n=== SD-Boot Companion Built & Audited ===")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
