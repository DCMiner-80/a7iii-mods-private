#!/usr/bin/env python3
"""Comprehensive Unicorn ARMv7 verification of Pro422Bitrate.mod against real ILCE-7M3 4.04 av-cam.bin."""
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
MOD_PATH = HERE.parents[1] / "components" / "Pro422Bitrate.mod"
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
    0x63957624 - PHYS_DELTA,
    0x63689922 - PHYS_DELTA,
}

MOD_BASE = 0x0C850000
STACK_TOP = 0x50400000
RET_SENTINEL = 0x50500000


def parse_expected_blocks():
    txt = (HERE / "p422_blocks.h").read_text()
    stk_hex = re.search(r"STOCK_BYTES\[[^\]]+\]\s*=\s*\{([^}]*)\}", txt, re.S).group(1)
    tgt_hex = re.search(r"TARGET_BYTES\[[^\]]+\]\s*=\s*\{([^}]*)\}", txt, re.S).group(1)
    stk_b = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", stk_hex))
    tgt_b = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", tgt_hex))
    blk_s = re.search(r"BLK\[N_BLOCKS\]\s*=\s*\{(.*?)\n\};", txt, re.S).group(1)
    out = []
    for m in re.finditer(r"\{\s*0x([0-9a-fA-F]+)u,\s*(\d+)u,\s*(\d+)u", blk_s):
        va, off, n = int(m.group(1), 16), int(m.group(2)), int(m.group(3))
        out.append((va, stk_b[off:off+n], tgt_b[off:off+n]))
    assert len(out) == 198, len(out)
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
            elif path == "/tmp_bt/mods/pro_422_bitrate.log":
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


def main():
    code, on_off, off_off = load_mod(MOD_PATH)
    orig = bytearray(AVCAM_PATH.read_bytes())
    # Overlay real stock NTSC runtime RAM tables (for v7h slot 24 blocks in .bss)
    for fname, base in [
        ("mem_rt_t14_0x64200000.bin", 0x64200000), ("mem_rt_t10_0x64201608.bin", 0x64201608),
        ("mem_rt_t18_0x641fece8.bin", 0x641FECE8), ("mem_rt_t40_0x641ff674.bin", 0x641FF674),
        ("mem_rt_t1c_0x6460bb60.bin", 0x6460BB60), ("mem_rt_t44_0x6460b80a.bin", 0x6460B80A),
    ]:
        d = (DUMP_DIR / fname).read_bytes()
        off = (base - PHYS_DELTA) - AVCAM_PHYS
        orig[off : off + len(d)] = d
    orig = bytes(orig)
    assert len(orig) > (G3C_PHYS - AVCAM_PHYS)
    assert orig[G3C_PHYS - AVCAM_PHYS] == 0x00, "G+0x3c is not 0 in stock av-cam.bin"

    # 1. Verify all 198 stock bytes match real 4.04 av-cam.bin + live stock tables
    for va, stk, _tgt in EXPECTED_BLOCKS:
        off = (va - PHYS_DELTA) - AVCAM_PHYS
        assert orig[off : off + len(stk)] == stk, f"Stock mismatch at {va:#x}"
    print("[PASS] 1. All 198 blocks match real 4.04 av-cam.bin + runtime stock bytes")

    # 2. ON writes exact 198 blocks (728 bytes), nothing else
    img = bytearray(orig)
    ret, log, writes = run_life(code, on_off, 1, img)
    assert ret == 0 and "p422_on 000000c6" in log, f"ON failed: ret={ret}, log={log!r}"
    assert "p422_pre_on 00000000" in log and log.index("p422_pre_on") < log.index("p422_on "), log
    assert len(writes) == 198
    expected_img = bytearray(orig)
    for va, _stk, tgt in EXPECTED_BLOCKS:
        off = (va - PHYS_DELTA) - AVCAM_PHYS
        expected_img[off : off + len(tgt)] = tgt
    assert img == expected_img, "Patched image differs from expected!"
    print("[PASS] 2. ON patches exact 198 blocks (728 B: 30 Pro422 + 168 v7h), zero unintended changes")

    # 3. ON again is idempotent (0 writes)
    ret, log, writes = run_life(code, on_off, 1, img)
    assert ret == 0 and "p422_on 00000000" in log and len(writes) == 0
    assert "p422_pre_on 000000c6" in log, log
    print("[PASS] 3. Second ON is idempotent (0 writes), pre-count 000000c6 (198)")

    # 4. OFF restores byte-identical stock
    ret, log, writes = run_life(code, off_off, 0, img)
    assert ret == 0 and "p422_off 000000c6" in log and len(writes) == 198
    assert "p422_pre_off 000000c6" in log, log
    assert img == orig, "OFF did not restore exact stock image!"
    print("[PASS] 4. OFF restores byte-for-byte identical 4.04 stock")

    # 5. Second OFF is idempotent (0 writes)
    ret, log, writes = run_life(code, off_off, 0, img)
    assert ret == 0 and "p422_off 00000000" in log and len(writes) == 0
    assert "p422_pre_off 00000000" in log, log
    print("[PASS] 5. Second OFF is idempotent (0 writes), pre-count 00000000")

    # 6. Refusal on G+0x3c != 0 (ON refused; OFF still allowed)
    img_g = bytearray(orig)
    img_g[G3C_PHYS - AVCAM_PHYS] = 0x01
    ret, log, writes = run_life(code, on_off, 1, img_g)
    assert ret == -4 and "g3c_nonzero 00000001" in log and len(writes) == 0
    ret, log, writes = run_life(code, off_off, 0, img_g)
    assert ret == 0 and len(writes) == 0
    assert "p422_pre" not in run_life(code, on_off, 1, img_g)[1]  # refused before the block scan: no state line
    print("[PASS] 6. G+0x3c != 0 refuses ON (0 writes) and allows OFF")

    # 7. Refusal on bad LIRO header
    img_bad = bytearray(orig)
    img_bad[4] ^= 0xFF
    ret, log, writes = run_life(code, on_off, 1, img_bad)
    assert ret == -2 and "liro_bad" in log and len(writes) == 0
    print("[PASS] 7. Bad LIRO header refused (0 writes)")

    # 8. Refusal on unexpected block byte
    img_u = bytearray(orig)
    img_u[(0x63e34079 - PHYS_DELTA) - AVCAM_PHYS] = 0x99
    ret, log, writes = run_life(code, on_off, 1, img_u)
    assert ret == -6 and "unexpected_blk 63e34079" in log and len(writes) == 0
    print("[PASS] 8. Unexpected block byte refused (0 writes)")

    # 9. Refusal on /dev/mem open error
    ret, log, writes = run_life(code, on_off, 1, bytearray(orig), fail_open=True)
    assert ret == -1 and "open_err" in log and len(writes) == 0
    print("[PASS] 9. /dev/mem open error handled cleanly")

    # 10. Rollback on partial write failure (fail on write #13)
    img_rb = bytearray(orig)
    ret, log, writes = run_life(code, on_off, 1, img_rb, fail_write_num=13)
    assert ret == -7 and "write_fail_rb 0000000c" in log
    assert img_rb == orig, "Rollback did not restore exact stock image!"
    print("[PASS] 10. Partial write failure rolls back all 12 prior blocks cleanly")

    # 11. Read-only pre-state on a half-patched image (blocks 0..9 target): count 0000000a, ON fills the other 188.
    img_h = bytearray(orig)
    for va, _stk, tgt in EXPECTED_BLOCKS[:10]:
        off = (va - PHYS_DELTA) - AVCAM_PHYS
        img_h[off : off + len(tgt)] = tgt
    ret, log, writes = run_life(code, on_off, 1, img_h)
    assert ret == 0 and "p422_pre_on 0000000a" in log and "p422_on 000000bc" in log and len(writes) == 188, log
    print("[PASS] 11. Pre-state count reports a partially patched table (0000000a), then ON writes the other 188")

    # 12. 6K 24p/30p lockout: signature 0x63957624 patched -> refuse ON and OFF, 0 writes
    for on_arg, entry in ((1, on_off), (0, off_off)):
        img = bytearray(orig)
        o = (0x63957624 - PHYS_DELTA) - AVCAM_PHYS
        img[o:o + 4] = bytes([0x01, 0x20, 0x70, 0x47])
        before = bytes(img)
        ret, log, writes = run_life(code, entry, on_arg, img)
        assert ret == -8 and not writes and bytes(img) == before and "p422_6k_on 01207047" in log, (ret, log)
    print("[PASS] 12. 6K 24p/30p signature present -> ON and OFF refused (ret -8, 0 writes)")
    print("\nALL 12 UNICORN CHECKS PASSED!")


if __name__ == "__main__":
    main()
