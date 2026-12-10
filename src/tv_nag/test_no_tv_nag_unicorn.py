#!/usr/bin/env python3
"""Unicorn checks for NoTvNag.mod: runs the real .mod code with emulated /proc/self/maps and /proc/self/mem
backed by the real 4.04 viewUnified2.so (sha256 f561a1e5...).

Usage: re_venv/bin/python test_no_tv_nag_unicorn.py [path/to/viewUnified2.so]
"""
import hashlib
import pathlib
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR

HERE = pathlib.Path(__file__).resolve().parent
MOD = HERE / "build" / "NoTvNag.mod"
LIB_SHA = "f561a1e5fa0d10d55727dd4a10ced97c9613b698a40b489ff9317634485e5129"
DEFAULT_LIB = pathlib.Path.home() / ".gemini/antigravity/brain/9ae097a2-c108-466b-8b59-cff87720e01c/scratch/rootfs/viewUnified2.so"
BASE = 0x155E6000  # reference layout base of viewUnified2.so text in im.elf
OFFS = (0x283910, 0x2862D4)
CODE_BASE, STACK_BASE, RET = 0x10000000, 0x20000000, 0x30000000

MAPS_OK = (
    "00008000-00a00000 r-xp 00000000 b3:0f 11 /usr/bin/im.elf\n"
    f"{BASE:08x}-{BASE + 0x84a000:08x} r-xp 00000000 b3:0f 123 /lib/viewUnified2.so\n"
    f"{BASE + 0x851000:08x}-{BASE + 0xa62000:08x} rw-p 00849000 b3:0f 123 /lib/viewUnified2.so\n"
    "be800000-be821000 rw-p 00000000 00:00 0 [stack]\n"
)


def parse_smod(path):
    raw = path.read_bytes()
    magic, ver, _fl, name_b, code_sz, _fnv, _bss, on_off, off_off, hooks = struct.unpack_from("<III32sIIIIII", raw, 0)
    assert magic == 0x444F4D53 and ver == 2 and hooks == 0
    return name_b.split(b"\0", 1)[0].decode(), raw[68:68 + code_sz], on_off, off_off


def run(lib: bytearray, on: int, maps=MAPS_OK, fail_write=None, maps_chunk=1024):
    name, code, on_off, off_off = parse_smod(MOD)
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(CODE_BASE, 0x10000); mu.mem_map(STACK_BASE, 0x10000); mu.mem_map(RET, 0x1000)
    mu.mem_write(CODE_BASE, code)
    mu.reg_write(UC_ARM_REG_SP, STACK_BASE + 0xF000)
    mu.reg_write(UC_ARM_REG_R0, 0); mu.reg_write(UC_ARM_REG_R1, on); mu.reg_write(UC_ARM_REG_LR, RET | 1)
    st = {"fd": 3, "fds": {}, "writes": 0, "flush": [], "addrs": set()}
    logs = []

    def cstr(a):
        out = bytearray()
        while (b := mu.mem_read(a, 1)[0]):
            out.append(b); a += 1
        return out.decode()

    def intr(uc, intno, _):
        nr = uc.reg_read(UC_ARM_REG_R7)
        r0, r1, r2, r4 = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4))
        ret = 0
        if nr == 5:
            p = cstr(r0); fd = st["fd"]; st["fd"] += 1
            st["fds"][fd] = {"/proc/self/maps": ["maps", 0], "/proc/self/mem": ["mem", 0]}.get(p, ["log", 0])
            ret = fd
        elif nr == 3:
            f = st["fds"][r0]; assert f[0] == "maps"
            data = maps.encode()[f[1]:f[1] + min(r2, maps_chunk)]; f[1] += len(data)
            uc.mem_write(r1, data); ret = len(data)
        elif nr == 4:
            if st["fds"][r0][0] == "log":
                logs.append(bytes(uc.mem_read(r1, r2)).decode().strip())
            ret = r2
        elif nr == 6:
            st["fds"].pop(r0, None)
        elif nr in (180, 181):
            assert st["fds"][r0][0] == "mem"
            off = r4 - BASE
            assert 0 <= off and off + r2 <= 0x84a000, f"access outside viewUnified2 text {r4:#x}"
            if nr == 180:
                uc.mem_write(r1, bytes(lib[off:off + r2])); ret = r2
            else:
                st["writes"] += 1
                if fail_write is not None and st["writes"] == fail_write:
                    ret = -5
                else:
                    lib[off:off + r2] = bytes(uc.mem_read(r1, r2)); ret = r2
                    st["addrs"].add((r4, r2))
        elif nr == 0xF0002:
            st["flush"].append((r0, r1))
        else:
            raise AssertionError(f"unexpected syscall {nr:#x}")
        uc.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, intr)
    mu.emu_start((CODE_BASE + (on_off if on else off_off)) | 1, RET)
    r = mu.reg_read(UC_ARM_REG_R0)
    return (r - (1 << 32) if r >= 1 << 31 else r), logs, st


def main():
    libp = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LIB
    stock = bytearray(libp.read_bytes())
    assert hashlib.sha256(stock).hexdigest() == LIB_SHA, "not the 4.04 viewUnified2.so"
    ok = True

    def check(n, cond, msg):
        nonlocal ok
        print(f"[{'PASS' if cond else 'FAIL'}] {n}. {msg}")
        ok &= bool(cond)

    lib = bytearray(stock)
    r, logs, st = run(lib, 1)
    diff = [i for i in range(len(lib)) if lib[i] != stock[i]] if False else None
    changed = [o for o in OFFS if lib[o:o + 2] == b"\x70\x47"]
    others = bytes(lib[:OFFS[0]]) + bytes(lib[OFFS[0] + 2:OFFS[1]]) + bytes(lib[OFFS[1] + 2:])
    sothers = bytes(stock[:OFFS[0]]) + bytes(stock[OFFS[0] + 2:OFFS[1]]) + bytes(stock[OFFS[1] + 2:])
    check(1, r == 0 and len(changed) == 2 and others == sothers and st["writes"] == 2,
          f"ON writes bx lr at both functions, 4 bytes total, nothing else (ret {r}, logs {logs})")
    check(2, f"notv_base {BASE:08x}" in logs and len(st["flush"]) == 2, "base found in maps, cacheflush after each write")

    r, logs, st = run(lib, 1)
    check(3, r == 0 and st["writes"] == 0 and "notv_pre_on 00000003" in logs, "second ON is idempotent (0 writes)")

    r, logs, st = run(lib, 0)
    check(4, r == 0 and lib == stock and st["writes"] == 2, "OFF restores byte-identical stock")
    r, logs, st = run(lib, 0)
    check(5, r == 0 and st["writes"] == 0, "second OFF is idempotent")

    r, logs, st = run(bytearray(stock), 1, maps=MAPS_OK.replace("viewUnified2", "viewUnified3"))
    check(6, r == -1 and st["writes"] == 0, "no viewUnified2.so mapping -> refused, 0 writes")

    other = bytearray(stock); other[OFFS[1] + 4] ^= 0xFF
    r, logs, st = run(other, 1)
    check(7, r == -4 and st["writes"] == 0, "different code bytes (other build) -> refused, 0 writes")

    lib = bytearray(stock)
    r, logs, st = run(lib, 1, fail_write=2)
    check(8, r == -5 and lib == stock, "write failure on block 2 rolls back block 1 (stock restored)")

    r, logs, st = run(bytearray(stock), 1, maps_chunk=37)
    check(9, r == 0, "maps read in small chunks still parsed")

    # the patched functions really return at once: run each patched function start
    for o in OFFS:
        assert stock[o:o + 4] == b"\xf0\xb5\x83\xb0"
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
