#!/usr/bin/env python3
"""Unicorn tests for Face120p.mod against real FW 4.04 libObj.so + libSysDef.so bytes."""
import pathlib
import struct
import sys
import unittest
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR,
)

HERE = pathlib.Path(__file__).resolve().parent
MOD = HERE / "build" / "Face120p.mod"

sys.path.insert(0, str(HERE.parents[1] / "tools"))
from buildenv import AVCAM_BIN as AVCAM, LIBOBJ_SO as LIBOBJ, LIBSYS_SO as LIBSYS  # noqa: E402

for _p in (MOD, LIBOBJ, LIBSYS, AVCAM):
    if not _p.exists():
        raise SystemExit(f"missing input: {_p}\nHint: run build_face_120p.py and set A7M3_FIRMWARE_DIR (see docs/DEVELOPMENT.md)")

MOD_BASE, STACK_TOP, LR_SENT = 0x50000000, 0x50200000, 0x501ff000
OBJ_BASE, SYS_BASE = 0x10000000, 0x20000000
AVCAM_PA = 0x035c6000


class TestFace120p(unittest.TestCase):
    def _run_case(self, corrupt_obj=False, corrupt_sys=False):
        raw = MOD.read_bytes()
        magic, ver, flags, name, csz, fnv, bss, on_off, off_off, nh = struct.unpack_from("<III32sIIIIII", raw, 0)
        self.assertEqual((magic, ver, nh), (0x444f4d53, 2, 0))
        self.assertEqual(name.split(b"\0")[0], b"Face Track 120p")
        code = raw[68 : 68 + csz]

        obj_bytes = LIBOBJ.read_bytes()
        sys_bytes = LIBSYS.read_bytes()
        av_orig = bytearray(AVCAM.read_bytes())
        av_mem = bytearray(av_orig)
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(MOD_BASE, 0x100000)
        uc.mem_map(STACK_TOP - 0x10000, 0x10000)
        uc.mem_write(MOD_BASE, code)
        uc.mem_write(LR_SENT & ~0xfff, b"\0")

        # Map exact real FW 4.04 libObj.so pages (0xb4f000..0xb51000)
        uc.mem_map(OBJ_BASE + 0xb4f000, 0x2000)
        orig_obj = bytearray(obj_bytes[0xb4f000 : 0xb51000])
        if corrupt_obj:
            orig_obj[0x744] ^= 0xff
        uc.mem_write(OBJ_BASE + 0xb4f000, bytes(orig_obj))

        # Map real FW 4.04 libSysDef.so .data segment (VA 0x20000..0x289000, file offset 0x18000..)
        sys_len = 0x270000
        uc.mem_map(SYS_BASE + 0x20000, sys_len)
        orig_sys = bytearray(sys_bytes[0x18000 : 0x18000 + sys_len]).ljust(sys_len, b"\0")
        if corrupt_sys:
            orig_sys[0x06e634 - 0x20000] ^= 0xff
        uc.mem_write(SYS_BASE + 0x20000, bytes(orig_sys))

        maps = (
            f"{OBJ_BASE:08x}-{OBJ_BASE+0x1200000:08x} r-xp 00000000 1f:00 1 /usr/lib/libObj.so\n"
            f"{SYS_BASE:08x}-{SYS_BASE+0x0019000:08x} r-xp 00000000 1f:00 2 /usr/lib/libSysDef.so\n"
        ).encode()
        files, log, mprots, flushes = {}, [], [], []
        nfd = [10]

        def svc(u, intno, ud):
            r0, r1, r2 = (u.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            n = u.reg_read(UC_ARM_REG_R7)
            ret = 0
            if n == 5:
                path = bytes(u.mem_read(r0, 64)).split(b"\0")[0].decode()
                fd = nfd[0]; nfd[0] += 1
                files[fd] = [path, maps if path == "/proc/self/maps" else b"", 0]
                ret = fd
            elif n == 3:
                f = files[r0]
                ch = f[1][f[2]:f[2]+r2]; f[2] += len(ch)
                u.mem_write(r1, ch); ret = len(ch)
            elif n == 4:
                d = bytes(u.mem_read(r1, r2))
                if files[r0][0].endswith("face_120p.log"):
                    log.append(d.decode().strip())
                ret = len(d)
            elif n == 6:
                files.pop(r0, None)
            elif n == 125:
                mprots.append((r0, r1, r2))
            elif n == 180:  # pread64(fd, buf, count, pad, off_lo, off_hi)
                phys = u.reg_read(UC_ARM_REG_R4)
                if files[r0][0] == "/dev/mem":
                    fo = phys - AVCAM_PA
                    ch = bytes(av_mem[fo:fo+r2]) if 0 <= fo and fo + r2 <= len(av_mem) else b"\x00" * r2
                    u.mem_write(r1, ch); ret = len(ch)
            elif n == 181:  # pwrite64(fd, buf, count, pad, off_lo, off_hi)
                phys = u.reg_read(UC_ARM_REG_R4)
                if files[r0][0] == "/dev/mem":
                    fo = phys - AVCAM_PA
                    d = bytes(u.mem_read(r1, r2))
                    av_mem[fo:fo+r2] = d; ret = len(d)
            elif n == 0x0f0002:
                flushes.append((r0, r1))
            u.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)

        uc.hook_add(UC_HOOK_INTR, svc)

        def call(off, arg):
            uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 64)
            uc.reg_write(UC_ARM_REG_R0, arg)
            uc.reg_write(UC_ARM_REG_LR, LR_SENT | 1)
            uc.emu_start((MOD_BASE + off) | 1, LR_SENT, count=500000)

        call(on_off, 1)
        after_on_obj = bytes(uc.mem_read(OBJ_BASE + 0xb4f000, 0x2000))
        after_on_sys = bytes(uc.mem_read(SYS_BASE + 0x20000, sys_len))
        after_on_av = (
            bytes(av_mem[0x56967e:0x569682]),
            bytes(av_mem[0x569690:0x569692]),
            bytes(av_mem[0x36eeec:0x36eeee]),
            bytes(av_mem[0x36ef0a:0x36ef0e]),
            bytes(av_mem[0x36ef38:0x36ef3a]),
        )
        if not corrupt_obj and not corrupt_sys:
            call(off_off, 0)
        after_off_obj = bytes(uc.mem_read(OBJ_BASE + 0xb4f000, 0x2000))
        after_off_sys = bytes(uc.mem_read(SYS_BASE + 0x20000, sys_len))
        after_off_av = (
            bytes(av_mem[0x56967e:0x569682]),
            bytes(av_mem[0x569690:0x569692]),
            bytes(av_mem[0x36eeec:0x36eeee]),
            bytes(av_mem[0x36ef0a:0x36ef0e]),
            bytes(av_mem[0x36ef38:0x36ef3a]),
        )
        return orig_obj, orig_sys, after_on_obj, after_on_sys, after_off_obj, after_off_sys, log, mprots, flushes, after_on_av, after_off_av

    def test_01_on_and_off_exact_roundtrip(self):
        orig_o, orig_s, on_o, on_s, off_o, off_s, log, mprots, flushes, on_av, off_av = self._run_case()
        self.assertIn("f120_on 00160022", log)
        self.assertIn("f120_off 00160022", log)
        self.assertIn("f120_rtos_on 00000005", log)
        self.assertIn("f120_rtos_off 00000005", log)
        self.assertEqual(on_av, tuple(bytes.fromhex(h) for h in ("4ff00100", "0120", "0122", "4ff00102", "0123")))
        self.assertEqual(off_av, tuple(bytes.fromhex(h) for h in ("40eb0300", "0020", "0022", "42eb0c02", "0023")))
        self.assertNotEqual(on_o, bytes(orig_o))
        self.assertNotEqual(on_s, bytes(orig_s))
        self.assertEqual(off_o, bytes(orig_o), "OFF must restore libObj.so byte-for-byte")
        self.assertEqual(off_s, bytes(orig_s), "OFF must restore libSysDef.so byte-for-byte")
        self.assertEqual(len(flushes), 2)
        self.assertEqual([p for _, _, p in mprots], [7, 5, 7, 5])

    def test_02_bad_obj_fingerprint_fails_closed(self):
        orig_o, orig_s, on_o, on_s, _, _, log, mprots, _, _, _ = self._run_case(corrupt_obj=True)
        self.assertTrue(any("f120_obj_fp" in x for x in log), log)
        self.assertEqual((on_o, on_s, mprots), (bytes(orig_o), bytes(orig_s), []))

    def test_03_bad_sysdef_fingerprint_fails_closed(self):
        orig_o, orig_s, on_o, on_s, _, _, log, mprots, _, _, _ = self._run_case(corrupt_sys=True)
        self.assertTrue(any("f120_sys_fp" in x for x in log), log)
        self.assertEqual((on_o, on_s, mprots), (bytes(orig_o), bytes(orig_s), []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
