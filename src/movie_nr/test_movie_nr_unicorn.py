#!/usr/bin/env python3
"""Comprehensive Unicorn ARMv7 verification of MovieNRLow.mod and MovieNROff.mod
against real ILCE-7M3 4.04 av-cam.bin + live Movie NR dump (MOV_NR_LIVE_20261210T083204Z_dump).
"""
import pathlib
import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP,
    UC_ARM_REG_LR, UC_ARM_REG_PC,
)

HERE = pathlib.Path(__file__).resolve().parent
CUSTOM_ROOT = HERE.parents[1]
AVCAM_PATH = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/emulator/a7m3_inputs/av-cam.bin")
LIVE_DUMP = pathlib.Path(
    "/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/experiments/a7iii-sensor-timing-tested/"
    "windows/camera_private/MOV_NR_LIVE_20261210T083204Z_dump/m3og_result.txt"
)

AVCAM_PHYS = 0x035C6000
PHYS_DELTA = 0x60000000
G3C_PHYS = 0x6433CCAC - PHYS_DELTA

CODE_BASE = 0x40000000
STACK_BASE = 0x50000000
RET_SENTINEL = 0x4FFF0000

STOCK_KN = bytes.fromhex("000300060008000a")
MD_BLOCKS = [(0x64341C14, STOCK_KN, bytes.fromhex("000001000200ffff")),
             (0x64341C24, STOCK_KN, bytes.fromhex("000001000200ffff"))]
ST_BLOCKS = [(0x64341C14, STOCK_KN, bytes.fromhex("0000010002000300")),
             (0x64341C24, STOCK_KN, bytes.fromhex("0000010002000300"))]
FB_BLOCKS = [
    (0x64341BF8, bytes.fromhex("0101010101"), bytes.fromhex("0000000000")),
    (0x64340D14, bytes.fromhex("00"), bytes.fromhex("10")),
]


def load_stock_ram() -> bytearray:
    ram = bytearray(AVCAM_PATH.read_bytes())
    # Overlay exact live Movie NR RAM tables dumped from the physical A7 III (4.04)
    for line in LIVE_DUMP.read_text().splitlines():
        if line.startswith("tbl 0x"):
            parts = line.split()
            va = int(parts[1], 16)
            data = bytes.fromhex(parts[2])
            off = (va - PHYS_DELTA) - AVCAM_PHYS
            ram[off : off + len(data)] = data
        elif line.startswith("dfenr_override 0x64340d14 = "):
            val = int(line.split("=")[1].strip(), 16)
            ram[(0x64340D14 - PHYS_DELTA) - AVCAM_PHYS] = val
    return ram


def parse_smod(path: pathlib.Path):
    raw = path.read_bytes()
    magic, ver, flags, name_b, code_sz, fnv, bss_sz, on_off, off_off, hook_cnt = struct.unpack_from(
        "<III32sIIIIII", raw, 0
    )
    assert magic == 0x444F4D53 and ver == 2
    assert hook_cnt == 0
    code_start = 68 + hook_cnt * 40
    code = raw[code_start : code_start + code_sz]
    return name_b.split(b"\x00", 1)[0].decode("ascii"), code, on_off, off_off


def run_life(mod_path: pathlib.Path, avcam_buf: bytearray, on: int, fail_open=False, fail_write_num=None):
    _name, code, on_off, off_off = parse_smod(mod_path)
    entry = on_off if on else off_off
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(CODE_BASE, 0x10000)
    mu.mem_map(STACK_BASE, 0x10000)
    mu.mem_map(RET_SENTINEL & ~0xFFF, 0x2000)
    mu.mem_write(CODE_BASE, code)
    mu.reg_write(UC_ARM_REG_SP, STACK_BASE + 0xF000)
    mu.reg_write(UC_ARM_REG_R0, 0)
    mu.reg_write(UC_ARM_REG_R1, 1 if on else 0)
    mu.reg_write(UC_ARM_REG_LR, RET_SENTINEL | 1)

    logs = []
    state = {"next_fd": 3, "fds": {}, "writes": 0}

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
        if intno != 2:
            return
        nr = uc.reg_read(UC_ARM_REG_R7)
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r4 = uc.reg_read(UC_ARM_REG_R4)

        if nr == 5:  # open
            path = read_cstr(r0)
            if path == "/dev/mem":
                if fail_open:
                    uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF & (-13))
                    return
                fd = state["next_fd"]; state["next_fd"] += 1
                state["fds"][fd] = "mem"
                uc.reg_write(UC_ARM_REG_R0, fd)
            else:
                fd = state["next_fd"]; state["next_fd"] += 1
                state["fds"][fd] = "log"
                uc.reg_write(UC_ARM_REG_R0, fd)
        elif nr == 6:  # close
            state["fds"].pop(r0, None)
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 4:  # write
            data = bytes(uc.mem_read(r1, r2))
            if state["fds"].get(r0) == "log":
                logs.append(data.decode("ascii", errors="replace").strip())
            uc.reg_write(UC_ARM_REG_R0, r2)
        elif nr == 180:  # pread64
            off = r4 - AVCAM_PHYS
            assert 0 <= off and off + r2 <= len(avcam_buf), f"pread OOB {r4:#x}+{r2}"
            uc.mem_write(r1, bytes(avcam_buf[off : off + r2]))
            uc.reg_write(UC_ARM_REG_R0, r2)
        elif nr == 181:  # pwrite64
            state["writes"] += 1
            if fail_write_num is not None and state["writes"] == fail_write_num:
                uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF & (-5))
                return
            off = r4 - AVCAM_PHYS
            assert 0 <= off and off + r2 <= len(avcam_buf), f"pwrite OOB {r4:#x}+{r2}"
            data = bytes(uc.mem_read(r1, r2))
            avcam_buf[off : off + r2] = data
            uc.reg_write(UC_ARM_REG_R0, r2)
        else:
            raise AssertionError(f"Unexpected syscall {nr}")

    mu.hook_add(UC_HOOK_INTR, hook_intr)
    mu.emu_start((CODE_BASE + entry) | 1, RET_SENTINEL)
    ret = mu.reg_read(UC_ARM_REG_R0)
    if ret >= 0x80000000:
        ret -= 0x100000000
    return ret, logs, state["writes"]


def verify_mod(mod_name: str, blocks: list, tag: str, stock_ram: bytearray):
    mod_path = CUSTOM_ROOT / "components" / mod_name
    ram = bytearray(stock_ram)

    # 1. Stock match
    for va, orig, _ in blocks:
        off = (va - PHYS_DELTA) - AVCAM_PHYS
        assert ram[off : off + len(orig)] == orig, f"{mod_name}: stock mismatch at {va:#x}"

    # 2. ON patches exact blocks, zero unintended diffs
    ret, logs, wr = run_life(mod_path, ram, on=1)
    assert ret == 0 and wr == len(blocks), f"{mod_name} ON failed: ret={ret} wr={wr} logs={logs}"
    assert logs == [f"{tag}_pre_on 00000000", f"{tag}_on {len(blocks):08x}"], f"Unexpected logs: {logs}"
    expected = bytearray(stock_ram)
    for va, _, patch in blocks:
        off = (va - PHYS_DELTA) - AVCAM_PHYS
        expected[off : off + len(patch)] = patch
    assert ram == expected, f"{mod_name}: unintended RAM diff after ON"

    # 3. Second ON is idempotent (0 writes)
    ret, logs, wr = run_life(mod_path, ram, on=1)
    assert ret == 0 and wr == 0 and logs == [f"{tag}_pre_on {len(blocks):08x}", f"{tag}_on 00000000"]

    # 4. OFF restores exact stock
    ret, logs, wr = run_life(mod_path, ram, on=0)
    assert ret == 0 and wr == len(blocks) and ram == stock_ram
    assert logs == [f"{tag}_pre_off {len(blocks):08x}", f"{tag}_off {len(blocks):08x}"]

    # 5. Second OFF is idempotent
    ret, logs, wr = run_life(mod_path, ram, on=0)
    assert ret == 0 and wr == 0 and logs == [f"{tag}_pre_off 00000000", f"{tag}_off 00000000"]

    # 6. G+0x3c != 0 refuses ON
    ram_g = bytearray(stock_ram)
    ram_g[G3C_PHYS - AVCAM_PHYS] = 0x01
    ret, logs, wr = run_life(mod_path, ram_g, on=1)
    assert ret == -4 and wr == 0 and logs == ["g3c_nz 00000001"]

    # 7. Bad LIRO refuses ON
    ram_l = bytearray(stock_ram)
    ram_l[4] ^= 0xFF
    ret, logs, wr = run_life(mod_path, ram_l, on=1)
    assert ret == -2 and wr == 0 and logs == ["liro_bad 00000000"]

    # 8. Unexpected block byte refuses ON
    ram_u = bytearray(stock_ram)
    va0 = blocks[0][0]
    ram_u[(va0 - PHYS_DELTA) - AVCAM_PHYS] = 0x77
    ret, logs, wr = run_life(mod_path, ram_u, on=1)
    assert ret == -6 and wr == 0 and logs == ["unexpected_blk 00000000"]

    # 9. /dev/mem open error handled cleanly
    ret, logs, wr = run_life(mod_path, bytearray(stock_ram), on=1, fail_open=True)
    assert ret == -1 and wr == 0 and logs == ["open_err 0000000d"]

    # 10. Partial write failure (block 2 fails) rolls back block 1 cleanly
    ram_rb = bytearray(stock_ram)
    ret, logs, wr = run_life(mod_path, ram_rb, on=1, fail_write_num=2)
    assert ret == -7 and ram_rb == stock_ram and logs[-1] == "wr_fail 00000001"

    print(f"[PASS] {mod_name}: all 10 Unicorn checks PASS")


def fw_interp(ram: bytearray, knots_va: int, table_va: int, x: int) -> int:
    """Run the camera's own CLinearInterp (0x63d46ac0 init, 0x63d46ad0 set x, 0x6396ca80 u16 value)."""
    B = 0x635C6000
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(B, (len(ram) + 0xFFFFF) & ~0xFFFFF)
    mu.mem_write(B, bytes(ram))
    mu.mem_map(STACK_BASE, 0x10000)
    mu.mem_map(RET_SENTINEL & ~0xFFF, 0x2000)
    obj = STACK_BASE + 0x100

    def call(fn, *args):
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        for r, v in zip(regs, args):
            mu.reg_write(r, v)
        mu.reg_write(UC_ARM_REG_SP, STACK_BASE + 0xF000)
        mu.reg_write(UC_ARM_REG_LR, RET_SENTINEL | 1)
        mu.emu_start(fn | 1, RET_SENTINEL, count=100000)
        return mu.reg_read(UC_ARM_REG_R0)

    call(0x63D46AC0, obj, 4)
    call(0x63D46AD0, obj, knots_va, x)
    return call(0x6396CA80, obj, table_va) & 0xFFFF


def main():
    stock_ram = load_stock_ram()
    verify_mod("NRMedium.mod", MD_BLOCKS, "nrmd", stock_ram)
    verify_mod("NRStrong.mod", ST_BLOCKS, "nrst", stock_ram)
    md_p = CUSTOM_ROOT / "components" / "NRMedium.mod"
    st_p = CUSTOM_ROOT / "components" / "NRStrong.mod"

    # Effect, with the camera's own CLinearInterp, on luma 0x64341c78 / 0x64341d4c and chroma 0x64341dd2 / 0x64341df4.
    tables = (0x64341C78, 0x64341D4C, 0x64341DD2, 0x64341DF4)
    def vals(ram, x):
        return tuple(fw_interp(ram, 0x64341C14, t_, x) for t_ in tables)
    xs = (0, 0x55, 0x200, 0x300, 0x600)
    ram = bytearray(stock_ram)
    stock = {x: vals(ram, x) for x in xs}
    ref2048, ref2560 = vals(ram, 2048), vals(ram, 2560)
    assert run_life(md_p, ram, 1)[0] == 0
    med = {x: vals(ram, x) for x in xs}
    # Strong refuses while Medium is ON (unexpected bytes), and writes nothing
    before = bytes(ram)
    ret, logs, wr = run_life(st_p, ram, 1)
    assert ret == -6 and wr == 0 and bytes(ram) == before, (ret, logs, wr)
    assert run_life(md_p, ram, 0)[0] == 0 and ram == stock_ram
    assert run_life(st_p, ram, 1)[0] == 0
    strong = {x: vals(ram, x) for x in xs}
    assert run_life(st_p, ram, 0)[0] == 0 and ram == stock_ram
    print("  values (luma c78, luma d4c, chroma dd2, chroma df4) by gain x:")
    for x in xs:
        print(f"    x={x:#06x}: stock {stock[x]}  medium {med[x]}  strong {strong[x]}")
    print(f"    stock at x=2048 {ref2048}, at x>=2560 {ref2560}")
    assert stock[0x200] == (0, 0, 0, 1)
    for x in xs[2:]:
        assert all(0 <= m - r <= 4 for m, r in zip(med[x], ref2048)), (x, med[x])  # gentle 2..65535 slope
        assert strong[x] == ref2560, (x, strong[x])
    assert med[0] == stock[0] and strong[0] == stock[0]
    print("[PASS] Firmware interpolation: Medium = stock x=2048 settings (+0..4), Strong = stock max, base ISO unchanged")
    print("[PASS] Medium/Strong guard each other (second refuses, 0 writes)")
    print("\nALL MOVIE NR UNICORN CHECKS PASSED!")


if __name__ == "__main__":
    main()
