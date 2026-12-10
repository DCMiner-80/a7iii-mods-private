#!/usr/bin/env python3
"""Unicorn verification of Sixk2430.mod ("6K 24p/30p") against real ILCE-7M3 4.04 av-cam.bin."""
import pathlib
import re
import struct
import sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR,
)

HERE = pathlib.Path(__file__).resolve().parent
MOD_PATH = HERE.parents[1] / "components" / "Sixk2430.mod"
AVCAM_PATH = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/emulator/a7m3_inputs/av-cam.bin")
DUMP_DIR = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/experiments/a7iii-sensor-timing-tested/windows/camera_private/CAMCORE_DUMP_20261209T025816Z_dump")

PHYS_DELTA = 0x60000000
AVCAM_PHYS = 0x035C6000
G3C_PHYS = 0x6433CCAC - PHYS_DELTA
FORBIDDEN_PA = {
    0x6433CCAC - PHYS_DELTA,
    0x635D6106 - PHYS_DELTA,
    0x63957D66 - PHYS_DELTA,
    0x63957FE2 - PHYS_DELTA,
}

MOD_BASE = 0x0C850000
STACK_TOP = 0x50400000
RET_SENTINEL = 0x50500000


def parse_expected_blocks():
    txt = (HERE / "sixk_blocks.h").read_text()
    stk_hex = re.search(r"STOCK_BYTES\[[^\]]+\]\s*=\s*\{([^}]*)\}", txt, re.S).group(1)
    tgt_hex = re.search(r"TARGET_BYTES\[[^\]]+\]\s*=\s*\{([^}]*)\}", txt, re.S).group(1)
    stk_b = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", stk_hex))
    tgt_b = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", tgt_hex))
    blk_s = re.search(r"BLK\[N_BLOCKS\]\s*=\s*\{(.*?)\n\};", txt, re.S).group(1)
    out = []
    for m in re.finditer(r"\{\s*0x([0-9a-fA-F]+)u,\s*(\d+)u,\s*(\d+)u", blk_s):
        va, off, n = int(m.group(1), 16), int(m.group(2)), int(m.group(3))
        out.append((va, stk_b[off:off+n], tgt_b[off:off+n]))
    assert len(out) == 41, len(out)
    return out


EXPECTED_BLOCKS = parse_expected_blocks()


def load_mod(path: pathlib.Path):
    raw = path.read_bytes()
    magic, ver, flags, name_b, code_sz, fnv, bss_sz, on_off, off_off, hook_cnt = struct.unpack_from(
        "<III32sIIIIII", raw, 0
    )
    assert magic == 0x444F4D53 and ver == 2 and hook_cnt == 0
    code = raw[68 : 68 + code_sz]
    return code, on_off, off_off


def run_life(code, entry_off, on_arg, mem_img: bytearray, *, fail_open=False, fail_write_num=None):
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(MOD_BASE, 0x10000)
    mu.mem_write(MOD_BASE, code)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)
    mu.mem_map(RET_SENTINEL, 0x1000)

    logs = []
    writes = []
    write_count = [0]

    def read_cstr(addr):
        out = bytearray()
        while True:
            b = mu.mem_read(addr, 1)[0]
            if b == 0:
                break
            out.append(b)
            addr += 1
        return out.decode("ascii", errors="replace")

    def hook_intr(uc, intno, user_data):
        assert intno == 2, f"Unexpected interrupt {intno}"
        nr = uc.reg_read(UC_ARM_REG_R7)
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r4 = uc.reg_read(UC_ARM_REG_R4)
        r5 = uc.reg_read(UC_ARM_REG_R5)
        if nr == 5:  # open
            path = read_cstr(r0)
            if path == "/dev/mem":
                uc.reg_write(UC_ARM_REG_R0, (-13 & 0xFFFFFFFF) if fail_open else 10)
            elif path == "/tmp_bt/mods/sixk_2430.log":
                uc.reg_write(UC_ARM_REG_R0, 11)
            else:
                raise AssertionError(f"Unexpected open path: {path}")
        elif nr == 6:  # close
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 4:  # write
            if r0 == 11:
                logs.append(bytes(uc.mem_read(r1, r2)).decode("ascii"))
                uc.reg_write(UC_ARM_REG_R0, r2)
            else:
                raise AssertionError(f"Unexpected write fd={r0}")
        elif nr == 180:  # pread64
            assert r0 == 10 and r5 == 0
            pa = r4
            off = pa - AVCAM_PHYS
            assert 0 <= off and off + r2 <= len(mem_img), f"pread OOB pa={pa:#x}"
            uc.mem_write(r1, bytes(mem_img[off : off + r2]))
            uc.reg_write(UC_ARM_REG_R0, r2)
        elif nr == 181:  # pwrite64
            assert r0 == 10 and r5 == 0
            pa = r4
            for bpa in range(pa, pa + r2):
                assert bpa not in FORBIDDEN_PA, f"FORBIDDEN WRITE at PA {bpa:#x}!"
            write_count[0] += 1
            if fail_write_num is not None and write_count[0] == fail_write_num:
                uc.reg_write(UC_ARM_REG_R0, (-5 & 0xFFFFFFFF))
                return
            off = pa - AVCAM_PHYS
            assert 0 <= off and off + r2 <= len(mem_img), f"pwrite OOB pa={pa:#x}"
            val = bytes(uc.mem_read(r1, r2))
            mem_img[off : off + r2] = val
            writes.append((pa, val))
            uc.reg_write(UC_ARM_REG_R0, r2)
        else:
            raise AssertionError(f"Unexpected syscall {nr}")

    mu.hook_add(UC_HOOK_INTR, hook_intr)
    mu.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
    mu.reg_write(UC_ARM_REG_LR, RET_SENTINEL | 1)
    mu.reg_write(UC_ARM_REG_R0, 0)
    mu.reg_write(UC_ARM_REG_R1, on_arg)

    mu.emu_start(MOD_BASE + entry_off, RET_SENTINEL)
    ret = mu.reg_read(UC_ARM_REG_R0)
    if ret >= 0x80000000:
        ret -= 0x100000000
    return ret, "".join(logs), writes



KIT_YC_STOCK = {  # runtime .data rows: stock values (from the v3 kit, which checks them on camera)
    0x6433A38C: bytes([1, 0, 0, 0]), 0x6433A3AC: bytes([0x95, 2, 0, 0]), 0x6433A3B0: bytes([1, 0, 0, 0]),
    0x6433A3F4: bytes([0x95, 2, 0, 0]), 0x6433A3F8: bytes([1, 0, 0, 0]),
    0x6433A418: bytes([0x95, 2, 0, 0]), 0x6433A41C: bytes([1, 0, 0, 0]),
}


def main():
    code, on_off, off_off = load_mod(MOD_PATH)
    orig = bytearray(AVCAM_PATH.read_bytes())
    for va, b in KIT_YC_STOCK.items():
        o = (va - PHYS_DELTA) - AVCAM_PHYS
        orig[o:o + len(b)] = b
    orig = bytes(orig)
    ok = True

    def check(n, cond, msg):
        nonlocal ok
        print(f"[{'PASS' if cond else 'FAIL'}] {n}. {msg}")
        ok &= bool(cond)

    def o(va):
        return (va - PHYS_DELTA) - AVCAM_PHYS

    check(1, all(orig[o(va):o(va) + len(s)] == s for va, s, _ in EXPECTED_BLOCKS),
          "41 stock blocks match av-cam.bin 4.04 (+ kit runtime YC rows)")

    img = bytearray(orig)
    ret, log, writes = run_life(code, on_off, 1, img)
    exp = bytearray(orig)
    for va, _s, t in EXPECTED_BLOCKS:
        exp[o(va):o(va) + len(t)] = t
    check(2, ret == 0 and len(writes) == 41 and img == exp and "sixk_on 00000029" in log,
          f"ON writes exactly the 41 kit blocks (174 B), nothing else (ret {ret})")
    on_img = bytes(img)
    ret, log, writes = run_life(code, on_off, 1, img)
    check(3, ret == 0 and not writes and "sixk_pre_on 00000029" in log, "second ON is idempotent")
    ret, log, writes = run_life(code, off_off, 0, img)
    check(4, ret == 0 and bytes(img) == orig and len(writes) == 41, "OFF restores byte-identical stock")

    img = bytearray(orig); img[o(0x6433CCAC)] = 1
    b = bytes(img); ret, log, writes = run_life(code, on_off, 1, img)
    check(5, ret == -4 and not writes and bytes(img) == b, "G+0x3c != 0 refuses ON")

    # Pro 422 lockout: its 4K 24p row patched -> refuse ON and OFF
    for n, (arg, ent) in ((6, (1, on_off)), (7, (0, off_off))):
        img = bytearray(on_img if arg == 0 else orig)
        img[o(0x63E34209):o(0x63E34209) + 6] = bytes.fromhex("7a3302010406")
        b = bytes(img); ret, log, writes = run_life(code, ent, arg, img)
        check(n, ret == -8 and not writes and bytes(img) == b and "sixk_p422_on 7a330201" in log,
              f"Pro 422 ON -> {'ON' if arg else 'OFF'} refused (ret {ret}, 0 writes)")

    img = bytearray(orig); img[o(0x63937D84)] = 0x55
    b = bytes(img); ret, log, writes = run_life(code, on_off, 1, img)
    check(8, ret == -6 and not writes and bytes(img) == b, "unexpected block bytes -> refused, 0 writes")

    img = bytearray(orig)
    ret, log, writes = run_life(code, on_off, 1, img, fail_write_num=20)
    check(9, ret == -7 and bytes(img) == orig, "write failure on block 20 rolls back the 19 before it")

    for va, _s, _t in EXPECTED_BLOCKS:
        assert not any(va <= f + PHYS_DELTA < va + len(_s) for f in FORBIDDEN_PA)
    check(10, True, "no block touches 0x6433ccac / 0x635d6106 / 0x63957d66 / 0x63957fe2")
    print("ALL 10 PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
