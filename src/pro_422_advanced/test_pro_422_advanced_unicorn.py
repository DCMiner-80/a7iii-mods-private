#!/usr/bin/env python3
"""Unicorn tests for Pro422Advanced.mod against the real ILCE-7M3 4.04 av-cam.bin (RTOS image as /dev/mem).

Covers: submenu table, stock bytes vs. firmware, defaults == production Pro 422 Bitrate bytes, every mode x option
(only that mode changes), OFF == stock image, live option change, standby gate (recording refuses / defers),
query fingerprint, refusals (LIRO, G+0x3c, 6K lockout, unknown bytes), rollback on a failed write, forbidden PAs.
Cannot show: real encoder behaviour, recorded bitrate, image quality (needs the camera).
"""
import json
import pathlib
import re
import struct
import sys
import unittest

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

HERE = pathlib.Path(__file__).resolve().parent
MOD = HERE / "build" / "Pro422Advanced.mod"
SYMS = json.loads((HERE / "build" / "symbols.json").read_text())
AVCAM = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/emulator/a7m3_inputs/av-cam.bin")
PROD_TABLE = HERE.parent / "pro_422_bitrate" / "p422_blocks.h"
PHYS_DELTA, AVCAM_PHYS = 0x60000000, 0x035c6000
G3C_PA = 0x6433ccac - PHYS_DELTA
SIXK_PA = 0x63957624 - PHYS_DELTA
FORBIDDEN_PA = {va - PHYS_DELTA for va in (0x6433ccac, 0x635d6106, 0x63957d66, 0x63957fe2, 0x63957624, 0x63689922)}
MOD_BASE, STACK_TOP, LR_SENT = 0x50000000, 0x50400000, 0x500ff000
LIVE_VU, REF_VU = 0x18000000, 0x1436c000
ISREC = LIVE_VU + 0x2eddb2
ISREC_FP = bytes.fromhex("80b5162200af0323bde8804071f60dbb")
DUMP_DIR = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/experiments/a7iii-sensor-timing-tested/"
                        "windows/camera_private/CAMCORE_DUMP_20261209T025816Z_dump")


def stock_image():
    """av-cam.bin + the stock runtime RAM tables the v7h blocks live in (camera dump 2026-12-09, as the
    production Pro 422 test does)."""
    img = bytearray(AVCAM.read_bytes())
    for fname, base in [("mem_rt_t14_0x64200000.bin", 0x64200000), ("mem_rt_t10_0x64201608.bin", 0x64201608),
                        ("mem_rt_t18_0x641fece8.bin", 0x641FECE8), ("mem_rt_t40_0x641ff674.bin", 0x641FF674),
                        ("mem_rt_t1c_0x6460bb60.bin", 0x6460BB60), ("mem_rt_t44_0x6460b80a.bin", 0x6460B80A)]:
        d = (DUMP_DIR / fname).read_bytes()
        off = (base - PHYS_DELTA) - AVCAM_PHYS
        img[off: off + len(d)] = d
    return bytes(img)


STOCK_IMG = stock_image()


def parse_table():
    t = (HERE / "p422a_table.h").read_text()
    pool = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})",
                                                 re.search(r"P4A_POOLB\[P4A_POOL\] = \{(.*?)\};", t, re.S).group(1)))
    blks = [(int(m.group(1), 16), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5))
            for m in re.finditer(r"\{ 0x([0-9a-f]+)u,\s*(\d+)u,\s*(\d+)u, (\d+)u \}, /\* (\w+) \*/", t)]
    return pool, blks


POOL, BLKS = parse_table()
SUBMENU = json.loads((HERE / "p422a_submenu.json").read_text())


def variant(b, v):
    va, off, ln, nv, name = BLKS[b]
    return POOL[off + v * ln: off + (v + 1) * ln]


def prod_target():
    t = PROD_TABLE.read_text()
    tgt = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})",
                                                re.search(r"TARGET_BYTES\[[^\]]+\]\s*=\s*\{([^}]*)\}", t, re.S).group(1)))
    return {int(m.group(1), 16): tgt[int(m.group(2)): int(m.group(2)) + int(m.group(3))]
            for m in re.finditer(r"\{\s*0x([0-9a-fA-F]+)u,\s*(\d+)u,\s*(\d+)u", t)}


class Cam:
    def __init__(self, opts=None, rec=0, fingerprint=True, img=None):
        raw = MOD.read_bytes()
        (self.magic, ver, self.flags, name, csz, fnv, self.bss_size, self.on_off, self.off_off,
         self.nh) = struct.unpack_from("<III32sIIIIII", raw, 0)
        self.raw, self.csz = raw, csz
        self.name = name.split(b"\0")[0].decode()
        code = bytearray(raw[68: 68 + csz])
        pos = 68 + csz
        m, nlib, nrel = struct.unpack_from("<IHH", raw, pos)
        assert m == 0x31434c52
        pos += 8
        bias = []
        for _ in range(nlib):
            lo, hi = struct.unpack_from("<II", raw, pos)
            bias.append(LIVE_VU - lo)
            pos += 32
        self.relocs = []
        for _ in range(nrel):
            e = struct.unpack_from("<I", raw, pos)[0]
            pos += 4
            off = e & 0xffffff
            old = struct.unpack_from("<I", code, off)[0]
            struct.pack_into("<I", code, off, (old + bias[e >> 24]) & 0xffffffff)
            self.relocs.append((off, old))
        self.smnu = pos + 4
        self.img = bytearray(img if img is not None else STOCK_IMG)
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(MOD_BASE, 0x100000)
        uc.mem_map(STACK_TOP - 0x20000, 0x20000)
        uc.mem_map(LIVE_VU + 0x2ed000, 0x2000)
        uc.mem_write(MOD_BASE, bytes(code))
        uc.mem_write(ISREC, ISREC_FP if fingerprint else b"\x70\x47" * 8)
        self.bss = MOD_BASE + SYMS["symbols"]["__smod_bss"]
        self.set_opts(opts if opts is not None else [s[1] for s in self.submenu()[3]])
        self.rec, self.q_calls, self.log, self.writes = rec, 0, [], []
        self.fail_write_at = None
        uc.hook_add(UC_HOOK_INTR, self._svc)
        uc.hook_add(UC_HOOK_CODE, self._isrec, begin=ISREC, end=ISREC + 1)

    def submenu(self):
        raw, p = self.raw, self.smnu
        m, cnt, cfg_off, _r, cfg_call = struct.unpack_from("<IBBHI", raw, p)
        items = []
        for i in range(cnt):
            q = p + 12 + i * 136
            oc, dv = raw[q], raw[q + 1]
            items.append((raw[q + 4: q + 28].split(b"\0")[0].decode(), dv,
                          [raw[q + 28 + k * 18: q + 46 + k * 18].split(b"\0")[0].decode() for k in range(oc)]))
        return m, cfg_off, cfg_call, items

    def set_opts(self, opts):
        self.uc.mem_write(self.bss, bytes(opts) + b"\0" * (8 - len(opts)))

    def _isrec(self, uc, addr, size, ud):
        self.q_calls += 1
        uc.reg_write(UC_ARM_REG_R0, self.rec)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _svc(self, uc, intno, ud):
        n = uc.reg_read(UC_ARM_REG_R7)
        r0, r1, r2, r4 = (uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4))
        ret = 0
        if n == 5:
            path = bytes(uc.mem_read(r0, 64)).split(b"\0")[0].decode()
            ret = 10 if path == "/dev/mem" else 11
        elif n == 4:
            self.log.append(bytes(uc.mem_read(r1, r2)).decode().strip())
            ret = r2
        elif n == 180:
            off = r4 - AVCAM_PHYS
            assert 0 <= off and off + r2 <= len(self.img), hex(r4)
            uc.mem_write(r1, bytes(self.img[off: off + r2]))
            ret = r2
        elif n == 181:
            assert not any(pa in FORBIDDEN_PA for pa in range(r4, r4 + r2)), f"FORBIDDEN write {r4:#x}"
            self.writes.append((r4, r2))
            if self.fail_write_at is not None and len(self.writes) == self.fail_write_at:
                ret = (-5) & 0xffffffff
            else:
                off = r4 - AVCAM_PHYS
                self.img[off: off + r2] = bytes(uc.mem_read(r1, r2))
                ret = r2
        uc.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)

    def call(self, off, arg):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_R0, arg)
        uc.reg_write(UC_ARM_REG_R1, 0xdeadbeef)       # the core leaves r1 = arg; prove we never read it
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
        uc.reg_write(UC_ARM_REG_LR, LR_SENT | 1)
        uc.emu_start((MOD_BASE + (off & ~1)) | 1, LR_SENT, count=20_000_000)
        return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]

    def on(self):
        return self.call(self.on_off, 1)

    def off(self):
        return self.call(self.off_off, 0)

    def cfg(self, reason=2):
        return self.call(SYMS["symbols"]["p4a_cfg"], reason)

    def block(self, b):
        va, off, ln, nv, name = BLKS[b]
        o = va - PHYS_DELTA - AVCAM_PHYS
        return bytes(self.img[o: o + ln])


DEFAULTS = [3, 3, 2, 2, 3, 2]
MODE_BLOCKS = [list(range(m * 5, m * 5 + 5)) for m in range(6)]


class T(unittest.TestCase):
    def test_01_submenu(self):
        c = Cam()
        self.assertEqual(c.name, "Pro 422 Advanced")
        self.assertTrue(c.flags & 4 and c.flags & 32)
        self.assertEqual(c.nh, 0)
        m, cfg_off, cfg_call, items = c.submenu()
        self.assertEqual(cfg_off, 0)
        self.assertEqual(cfg_call & ~1, SYMS["symbols"]["p4a_cfg"] & ~1)
        self.assertEqual([i[0] for i in items], ["4K 24p", "4K 30p", "HD 24p", "HD 30p", "HD 60p", "HD 120p"])
        self.assertEqual([i[1] for i in items], DEFAULTS)
        self.assertEqual(items[4][2], ["Stock", "422 100M", "422 194M", "194M+v7h"])
        self.assertEqual(len(c.relocs), 1)
        self.assertEqual(c.relocs[0][1], REF_VU + 0x2eddb3)

    def test_02_variant0_is_firmware_stock(self):
        for b, (va, off, ln, nv, name) in enumerate(BLKS):
            o = va - PHYS_DELTA - AVCAM_PHYS
            self.assertEqual(variant(b, 0), STOCK_IMG[o: o + ln], name)

    def test_03_defaults_equal_production_pro422(self):
        c = Cam()
        self.assertEqual(c.on(), 0)
        tgt = prod_target()
        self.assertEqual(len(tgt), 198)
        for b, (va, off, ln, nv, name) in enumerate(BLKS):
            self.assertEqual(c.block(b), tgt[va], name)
        self.assertTrue(any(l.startswith("p4a_cycle") for l in c.log))

    def test_04_off_restores_exact_image(self):
        c = Cam()
        c.on()
        self.assertEqual(c.off(), 0)
        self.assertEqual(bytes(c.img), STOCK_IMG)

    def test_05_every_mode_option_isolated(self):
        items = Cam().submenu()[3]
        for m, (label, dv, opts) in enumerate(items):
            for o in range(len(opts)):
                sel = [0] * 6
                sel[m] = o
                c = Cam(sel)
                self.assertEqual(c.on(), 0, (label, o))
                changed = [b for b in range(len(BLKS)) if c.block(b) != variant(b, 0)]
                allowed = set(MODE_BLOCKS[m]) | (set(range(30, 198)) if opts[o] == "194M+v7h" else set())
                self.assertTrue(set(changed) <= allowed, (label, opts[o], changed[:5]))
                if o == 0:
                    self.assertEqual(changed, [], label)
                if opts[o] == "194M+v7h":
                    self.assertTrue(set(range(30, 198)) <= set(changed))
                c.off()
                self.assertEqual(bytes(c.img), STOCK_IMG, (label, o))

    def test_06_rate_bytes(self):
        exp = {"422 100M": ("68201700", "07", "05"), "422 150M": ("46c32300", "08", "06"),
               "422 194M": ("d1402e00", "08", "06"), "422 200M": ("08af2f00", "08", "06"),
               "194M+v7h": ("d1402e00", "08", "06")}
        items = Cam().submenu()[3]
        for m, (label, dv, opts) in enumerate(items):
            for o, name in enumerate(opts):
                if name == "Stock":
                    continue
                sel = [0] * 6
                sel[m] = o
                c = Cam(sel)
                c.on()
                avc, br, c1, c2, ch = MODE_BLOCKS[m]
                self.assertEqual((c.block(br).hex(), c.block(c1).hex(), c.block(c2).hex()), exp[name], (label, name))
                self.assertEqual(c.block(avc)[0], 0x7a)         # High 4:2:2 profile
                self.assertEqual(c.block(avc)[2:4], b"\x02\x01")  # 4:2:2, bit-depth flag

    def test_07_live_change_only_touches_one_block(self):
        c = Cam()
        c.on()
        before = bytes(c.img)
        c.writes.clear()
        c.set_opts([2, 3, 2, 2, 3, 2])        # 4K 24p: 200 -> 150
        c.cfg(2)
        self.assertEqual(len(c.writes), 1, c.writes)    # only the 4k24 bitrate word (c1/c2 identical)
        br = BLKS[1]
        self.assertEqual(c.writes[0], (br[0] - PHYS_DELTA, 4))
        self.assertEqual(c.block(1).hex(), "46c32300")
        diff = [i for i in range(len(before)) if before[i] != c.img[i]]
        self.assertEqual(len(diff), 3)          # 0x2faf08 -> 0x23c346 differs in 3 bytes

    def test_08_change_while_recording_is_deferred(self):
        c = Cam()
        c.on()
        c.rec = 1
        c.writes.clear()
        c.set_opts([0] * 6)
        c.cfg(2)
        self.assertEqual(c.writes, [])
        self.assertIn("p4a_rec_deferred 00000001", c.log)

    def test_09_on_while_recording_refused(self):
        c = Cam(rec=1)
        self.assertEqual(c.on(), -10)
        self.assertEqual(c.writes, [])
        self.assertEqual(bytes(c.img), STOCK_IMG)

    def test_10_off_while_recording_still_restores(self):
        c = Cam()
        c.on()
        c.rec = 1
        self.assertEqual(c.off(), 0)                    # OFF always goes back to stock
        self.assertEqual(bytes(c.img), STOCK_IMG)

    def test_11_fingerprint_mismatch_counts_as_recording(self):
        c = Cam(fingerprint=False)
        self.assertEqual(c.on(), -10)
        self.assertEqual(c.q_calls, 0)
        self.assertTrue(any(l.startswith("p4a_qfp_bad") for l in c.log))

    def test_12_refusals(self):
        img = bytearray(STOCK_IMG)
        img[0:4] = b"\0\0\0\0"
        c = Cam(img=img)
        self.assertEqual(c.on(), -2)
        img = bytearray(STOCK_IMG)
        img[G3C_PA - AVCAM_PHYS] = 1
        c = Cam(img=img)
        self.assertEqual(c.on(), -4)
        img = bytearray(STOCK_IMG)
        img[SIXK_PA - AVCAM_PHYS] ^= 0xff
        c = Cam(img=img)
        self.assertEqual(c.on(), -8)
        self.assertEqual(c.off(), -8)
        img = bytearray(STOCK_IMG)
        va = BLKS[50][0]
        img[va - PHYS_DELTA - AVCAM_PHYS] ^= 0x5a
        c = Cam(img=img)
        self.assertEqual(c.on(), -6)
        self.assertEqual(c.writes, [])

    def test_13_rollback_on_write_failure(self):
        for at in (1, 7, 60, 198):
            c = Cam()
            c.fail_write_at = at
            self.assertEqual(c.on(), -7, at)
            self.assertEqual(bytes(c.img), STOCK_IMG, at)

    def test_14_accepts_production_pack_state(self):
        c = Cam()
        tgt = prod_target()
        for va, b in tgt.items():
            o = va - PHYS_DELTA - AVCAM_PHYS
            c.img[o: o + len(b)] = b
        self.assertEqual(c.off(), 0)
        self.assertEqual(bytes(c.img), STOCK_IMG)

    def test_15_out_of_range_option_uses_default(self):
        c = Cam([9, 9, 9, 9, 9, 9])
        c.on()
        d = Cam()
        d.on()
        self.assertEqual(c.img, d.img)

    def test_16_cycle_logged_once(self):
        c = Cam()
        c.on()
        c.set_opts(DEFAULTS)
        c.cfg(2)
        self.assertEqual(sum(1 for l in c.log if l.startswith("p4a_cycle")), 1)

    def test_18_cycle_logged_when_v7h_turns_off(self):
        # v7h holds 2 RTOS .text patches: turning it off also needs the power-switch cycle (audit 2026-12-13)
        c = Cam()
        c.on()
        c.log.clear()
        self.assertEqual(c.off(), 0)
        self.assertEqual(bytes(c.img), STOCK_IMG)
        cyc = [l for l in c.log if l.startswith("p4a_cycle")]
        self.assertEqual(len(cyc), 1)

    def test_17_idempotent_on(self):
        c = Cam()
        c.on()
        c.writes.clear()
        self.assertEqual(c.on(), 0)
        self.assertEqual(c.writes, [])


if __name__ == "__main__":
    unittest.main(verbosity=2 if "-v" in sys.argv else 1, argv=[sys.argv[0]])
