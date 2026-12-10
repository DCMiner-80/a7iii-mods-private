#!/usr/bin/env python3
"""Unicorn ARMv7 verification of mlv2_sd_boot_hook.so DT_INIT_ARRAY constructor."""
import pathlib
import struct
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_INTR
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR,
)

HERE = pathlib.Path(__file__).resolve().parent
HOOK_SO = HERE / "build" / "mlv2_sd_boot_hook.so"
LOAD_BASE = 0x40000000
STACK_TOP = 0x50400000
RET_SENTINEL = 0x50500000


def load_so(path: pathlib.Path):
    with path.open("rb") as f:
        elf = ELFFile(f)
        segs = []
        for seg in elf.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                segs.append((seg["p_vaddr"], seg["p_memsz"], seg.data()))
        init_arr = elf.get_section_by_name(".init_array")
        assert init_arr is not None and len(init_arr.data()) >= 4
        ctor_off = struct.unpack_from("<I", init_arr.data(), 0)[0]
    return segs, ctor_off


def run_ctor(segs, ctor_off, *, exe: str, uid: int = 0, disable: bool = False, worker_ok: bool = True, fork_ret: int = 0):
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(LOAD_BASE, 0x20000)
    for vaddr, memsz, data in segs:
        mu.mem_write(LOAD_BASE + vaddr, data)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)
    mu.mem_map(RET_SENTINEL, 0x1000)

    calls = []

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
        assert intno == 2
        nr = uc.reg_read(UC_ARM_REG_R7)
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        if nr == 85:  # readlink
            p = read_cstr(r0)
            calls.append(("readlink", p))
            b = exe.encode()[:r2]
            uc.mem_write(r1, b)
            uc.reg_write(UC_ARM_REG_R0, len(b))
        elif nr == 199:  # getuid32
            calls.append(("getuid32", uid))
            uc.reg_write(UC_ARM_REG_R0, uid)
        elif nr == 33:  # access
            p = read_cstr(r0)
            calls.append(("access", p))
            if p == "/setting/disable_sd_boot":
                uc.reg_write(UC_ARM_REG_R0, 0 if disable else (-2 & 0xFFFFFFFF))
            elif p == "/setting/mlv2_sd_boot.sh":
                uc.reg_write(UC_ARM_REG_R0, 0 if worker_ok else (-2 & 0xFFFFFFFF))
            else:
                uc.reg_write(UC_ARM_REG_R0, -2 & 0xFFFFFFFF)
        elif nr == 2:  # fork
            calls.append(("fork", fork_ret))
            uc.reg_write(UC_ARM_REG_R0, fork_ret)
        elif nr == 114:  # wait4
            calls.append(("wait4", r0))
            uc.reg_write(UC_ARM_REG_R0, r0)
        elif nr == 66:  # setsid
            calls.append(("setsid",))
            uc.reg_write(UC_ARM_REG_R0, 100)
        elif nr == 6:  # close
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif nr == 5:  # open
            p = read_cstr(r0)
            calls.append(("open", p, r1))
            uc.reg_write(UC_ARM_REG_R0, 0 if r1 == 0 else 1)
        elif nr == 63:  # dup2
            uc.reg_write(UC_ARM_REG_R0, r1)
        elif nr == 11:  # execve
            p = read_cstr(r0)
            a0 = read_cstr(struct.unpack("<I", uc.mem_read(r1, 4))[0])
            a1 = read_cstr(struct.unpack("<I", uc.mem_read(r1 + 4, 4))[0])
            calls.append(("execve", p, a0, a1))
            uc.emu_stop()
        elif nr == 1:  # exit
            calls.append(("exit", r0))
            uc.emu_stop()
        else:
            raise AssertionError(f"Unexpected syscall {nr}")

    mu.hook_add(UC_HOOK_INTR, hook_intr)
    mu.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
    mu.reg_write(UC_ARM_REG_LR, RET_SENTINEL)
    mu.emu_start(LOAD_BASE + ctor_off, RET_SENTINEL)
    return calls


def main():
    segs, ctor_off = load_so(HOOK_SO)

    # 1. Non-target process (/bin/busybox, /sbin/init) -> 0 forks!
    for other in ("/bin/busybox", "/sbin/init", "/usr/bin/usb"):
        c = run_ctor(segs, ctor_off, exe=other)
        assert not any(x[0] == "fork" for x in c), f"{other} forked: {c}"
    print("[PASS] 1. Non-target processes return immediately (0 forks)")

    # 2. Non-root uid -> 0 forks!
    c = run_ctor(segs, ctor_off, exe="/usr/bin/im.elf", uid=1000)
    assert not any(x[0] == "fork" for x in c)
    print("[PASS] 2. Non-root uid returns immediately (0 forks)")

    # 3. /setting/disable_sd_boot present -> 0 forks!
    c = run_ctor(segs, ctor_off, exe="/usr/bin/im.elf", disable=True)
    assert not any(x[0] == "fork" for x in c)
    print("[PASS] 3. /setting/disable_sd_boot disables hook (0 forks)")

    # 4. /setting/mlv2_sd_boot.sh missing -> 0 forks!
    c = run_ctor(segs, ctor_off, exe="/usr/bin/im.elf", worker_ok=False)
    assert not any(x[0] == "fork" for x in c)
    print("[PASS] 4. Missing worker script returns safely (0 forks)")

    # 5. Parent path on /usr/bin/im.elf -> fork + wait4 + clean return
    c = run_ctor(segs, ctor_off, exe="/usr/bin/im.elf", fork_ret=1234)
    assert ("fork", 1234) in c and ("wait4", 1234) in c
    print("[PASS] 5. Parent path on im.elf forks, reaps intermediate child, returns cleanly")

    # 6. Grandchild path on /usr/bin/im.elf -> setsid + /dev/null + execve(/bin/sh, /setting/mlv2_sd_boot.sh)
    c = run_ctor(segs, ctor_off, exe="/usr/bin/im.elf", fork_ret=0)
    assert ("execve", "/bin/sh", "sh", "/setting/mlv2_sd_boot.sh") in c
    print("[PASS] 6. Detached grandchild execs /bin/sh /setting/mlv2_sd_boot.sh")

    print("\nALL 6 SD-BOOT HOOK UNICORN CHECKS PASSED!")


if __name__ == "__main__":
    main()
