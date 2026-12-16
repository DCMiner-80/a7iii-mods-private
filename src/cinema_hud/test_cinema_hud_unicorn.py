#!/usr/bin/env python3
"""Unicorn tests for CinemaHUD.mod (ILCE-7M3 4.04, experimental).

Emulates: syscalls (open/read/write/close/mmap2/nanosleep/clock_gettime/rt_sigprocmask/clone), /proc/self/maps,
the movie OSD plane (640x480 RGBA4444), the Pro 422 encoder page (read-only), the Film Sims 3D shm page
(read-only) and WrapperSettingUtil::isMovieRecording. Any write outside the OSD plane, the mod's BSS, the stack
or the keeper stack fails the test. The keeper thread itself is not run: tests call hud_step(now) directly.
What this cannot show: real Sony repaint timing, the real image-area calibration, thread safety of the model query.
"""
import json
import pathlib
import struct
import sys
import unittest

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

HERE = pathlib.Path(__file__).resolve().parent
MOD = HERE / "build" / "CinemaHUD.mod"
SYMS = json.loads((HERE / "build" / "symbols.json").read_text())

MOD_BASE, STACK_TOP = 0x50000000, 0x50400000
ANON_BASE = 0x52000000           # keeper stack (mmap anon)
OSD_VA, OSD2_VA = 0x51000000, 0x51200000
ENC_VA, FS_VA = 0x51400000, 0x51500000
LIVE_VU, REF_VU = 0x18000000, 0x1436c000
ISREC = LIVE_VU + 0x2eddb2
ISREC_FP = bytes.fromhex("80b5162200af0323bde8804071f60dbb")   # viewUnified2.so 4.04 +0x2eddb2
LR_SENT = 0x500ff000
PLANE_PA, PLANE2_PA = 0xfe33a000, 0xfe3d0000
OSD_BYTES = 640 * 480 * 2
W, H = 640, 480
RED, WHITE, GREY, YELLOW, BOXBG = 0xf00f, 0xfffc, 0xccca, 0xfe0f, 0x000b

# Pro 422 rows (offsets in page 0x03e34000): profile row + bitrate word for 4k24 4k30 hd24 hd30 hd60 hd120.
AVC = [0x209, 0x079, 0x5f1, 0x529, 0x461, 0x2d1]
BR = [0x21c, 0x08c, 0x604, 0x53c, 0x474, 0x2e4]
STOCK_AVC = bytes([0x64, 0x33, 0x01, 0x00, 0x05, 0x07])
P422_AVC = bytes([0x7a, 0x33, 0x02, 0x01, 0x04, 0x06])
BR_200, BR_194, BR_STOCK = 0x2faf08, 0x2e40d1, 0x172068

# libbackup.so 4.04 (real bytes of Backup_get_datasize / Backup_read, sha256 b6420f8f...), fake settings store.
LIBB = 0x53000000
LIBBACKUP = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/emulator/a7m3_extracted_404/usr/lib/libbackup.so")
B_DSIZE, B_READ = LIBB + 0x1174, LIBB + 0x1204
ID_FPS, ID_FMT, ID_BR = 0x01070c9a, 0x01070c9c, 0x01070c9e
MODE_HD24 = {ID_FMT: 1, ID_FPS: 3, ID_BR: 0x0a}
MODE_4K24 = {ID_FMT: 6, ID_FPS: 3, ID_BR: 0x0e}


def guide_rect(gid):
    """Python twin of cg_guide_rect (cinema_geom.h)."""
    ratios = {1: (239, 100), 2: (235, 100), 3: (4, 3), 4: (1, 1), 5: (4, 5), 6: (9, 16)}
    num, den = ratios[gid]
    if num * 9 >= den * 16:
        h = min((720 * den + num // 2) // num, 405)
        return (0, 37 + (405 - h) // 2, 640, h)
    w = min((360 * num + den // 2) // den, 640)
    return ((640 - w) // 2, 37, w, 405)


class Cam:
    def __init__(self, cfg=None, fingerprint=True, libbackup=True, bk_bytes_ok=True):
        raw = MOD.read_bytes()
        (self.magic, ver, self.flags, name, csz, fnv, self.bss_size, self.on_off, self.off_off,
         self.nh) = struct.unpack_from("<III32sIIIIII", raw, 0)
        self.name = name.split(b"\0")[0].decode()
        self.raw = raw
        code = bytearray(raw[68 + self.nh * 40: 68 + self.nh * 40 + csz])
        pos = 68 + self.nh * 40 + csz
        m, nlib, nrel = struct.unpack_from("<IHH", raw, pos)
        assert m == 0x31434c52
        pos += 8
        self.libs, bias = [], []
        for _ in range(nlib):
            lo, hi = struct.unpack_from("<II", raw, pos)
            lname = raw[pos + 8: pos + 32].split(b"\0")[0].decode()
            self.libs.append(lname)
            bias.append(LIVE_VU - lo if lname == "viewUnified2.so" else 0)
            pos += 32
        self.relocs = []
        for _ in range(nrel):
            e = struct.unpack_from("<I", raw, pos)[0]
            pos += 4
            off, li = e & 0xffffff, e >> 24
            old = struct.unpack_from("<I", code, off)[0]
            struct.pack_into("<I", code, off, (old + bias[li]) & 0xffffffff)
            self.relocs.append((off, self.libs[li], old))
        pos += 4  # RLC1 fnv
        self.smnu_pos = pos
        self.code_size = csz
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(MOD_BASE, 0x100000)
        uc.mem_map(STACK_TOP - 0x20000, 0x20000)
        uc.mem_map(ANON_BASE, 0x20000)
        for va in (OSD_VA, OSD2_VA):
            uc.mem_map(va, 0x100000)
        uc.mem_map(ENC_VA, 0x1000)
        uc.mem_map(FS_VA, 0x1000)
        uc.mem_map(LIVE_VU + 0x2ed000, 0x2000)
        self.libbackup = libbackup
        uc.mem_map(LIBB, 0x2000)
        lb = bytearray(LIBBACKUP.read_bytes()[:0x1dfc])
        if not bk_bytes_ok:
            lb[0x1204 + 20] ^= 0xff
        uc.mem_write(LIBB, bytes(lb))
        self.store = dict(MODE_HD24)
        self.bk_calls = []          # (fn, id)
        self.bk_fail = False
        uc.mem_write(MOD_BASE, bytes(code))
        uc.mem_write(ISREC, ISREC_FP if fingerprint else b"\x70\x47" * 8)
        uc.mem_write(LR_SENT & ~0xfff, b"\0")
        self.bss = MOD_BASE + SYMS["symbols"]["__smod_bss"]
        self.enc_stock()
        self.fs_page(False)
        # option bytes: defaults unless given
        self.set_cfg(cfg or self.defaults())
        self.maps_plane = PLANE_PA
        self.rec = 0
        self.isrec_calls = 0
        self.log = []
        self.mmaps = []
        self.files = {}
        self.next_fd = 10
        self.bad_writes = []
        self.osd_writes = 0
        self.now_ms = 0
        uc.hook_add(UC_HOOK_INTR, self._svc)
        uc.hook_add(UC_HOOK_CODE, self._code, begin=ISREC, end=ISREC + 1)
        uc.hook_add(UC_HOOK_CODE, self._bk, begin=LIBB, end=LIBB + 0x1fff)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._wr)

    # ---- submenu table ----
    def submenu(self):
        raw, p = self.raw, self.smnu_pos
        m, cnt, cfg_off, _r, cfg_call = struct.unpack_from("<IBBHI", raw, p)
        items = []
        for i in range(cnt):
            q = p + 12 + i * 136
            oc, dv = raw[q], raw[q + 1]
            label = raw[q + 4: q + 28].split(b"\0")[0].decode()
            opts = [raw[q + 28 + k * 18: q + 46 + k * 18].split(b"\0")[0].decode() for k in range(oc)]
            items.append((label, dv, opts))
        return m, cfg_off, cfg_call, items

    def defaults(self):
        return [dv for _, dv, _ in self.submenu()[3]]

    def set_cfg(self, cfg):
        self.uc.mem_write(self.bss, bytes(cfg))

    def enc_stock(self):
        page = bytearray(0x1000)
        for a, b in zip(AVC, BR):
            page[a:a + 6] = STOCK_AVC
            page[b:b + 4] = struct.pack("<I", BR_STOCK)
        self.uc.mem_write(ENC_VA, bytes(page))

    def enc_p422(self):
        page = bytearray(self.uc.mem_read(ENC_VA, 0x1000))
        for i, (a, b) in enumerate(zip(AVC, BR)):
            page[a:a + 6] = P422_AVC
            page[b:b + 4] = struct.pack("<I", BR_194 if i in (2, 3, 4) else BR_200)
        self.uc.mem_write(ENC_VA, bytes(page))

    def fs_page(self, active):
        self.uc.mem_write(FS_VA, struct.pack("<III", 0x5A50434C if active else 0, 0, 1 if active else 0))

    # ---- hooks ----
    def _wr(self, uc, access, addr, size, value, ud):
        ok = (OSD_VA <= addr < OSD_VA + OSD_BYTES or OSD2_VA <= addr < OSD2_VA + OSD_BYTES or
              MOD_BASE <= addr < MOD_BASE + 0x100000 or STACK_TOP - 0x20000 <= addr < STACK_TOP or
              ANON_BASE <= addr < ANON_BASE + 0x20000)
        if not ok:
            self.bad_writes.append(addr)
        if OSD_VA <= addr < OSD_VA + OSD_BYTES:
            self.osd_writes += 1

    def _code(self, uc, addr, size, ud):
        self.isrec_calls += 1
        uc.reg_write(UC_ARM_REG_R0, self.rec)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))   # return without running Sony code

    def _bk(self, uc, addr, size, ud):
        rid = uc.reg_read(UC_ARM_REG_R0)
        if addr == B_DSIZE:
            self.bk_calls.append(("dsize", rid))
            ret = 1 if rid in self.store else -1
        elif addr == B_READ:
            self.bk_calls.append(("read", rid))
            if self.bk_fail or rid not in self.store:
                ret = -1
            else:
                uc.mem_write(uc.reg_read(UC_ARM_REG_R1), bytes([self.store[rid]]))
                ret = 1
        else:
            raise AssertionError("ran libbackup code at +%#x" % (addr - LIBB))
        uc.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _maps(self):
        lines = ["00008000-00100000 r-xp 00000000 1f:00 1 /usr/bin/im.elf",
                 "40000000-40096000 rw-s 22a80000 00:05 2 /dev/stream"]
        if self.maps_plane:
            lines.append("4a000000-4a096000 rw-s %08x 00:05 3 /dev/mem" % self.maps_plane)
        lines.append("4b000000-4b096000 r--s fe500000 00:05 3 /dev/mem")   # read-only: never chosen
        lines.append("4c000000-4c002000 r-xp 00000000 1f:00 9 /usr/lib/libbackup.so.bak")   # wrong name: ignored
        if self.libbackup:
            lines.append("%08x-%08x r-xp 00000000 1f:00 7 /usr/lib/libbackup.so" % (LIBB, LIBB + 0x2000))
            lines.append("%08x-%08x rw-p 00001dfc 1f:00 7 /usr/lib/libbackup.so" % (LIBB + 0x9000, LIBB + 0xa000))
        return ("\n".join(lines) + "\n").encode()

    def _svc(self, uc, intno, ud):
        r = [uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                                      UC_ARM_REG_R5)]
        n = uc.reg_read(UC_ARM_REG_R7)
        ret = 0
        if n == 5:   # open
            path = bytes(uc.mem_read(r[0], 64)).split(b"\0")[0].decode()
            fd = self.next_fd
            self.next_fd += 1
            self.files[fd] = [path, self._maps() if path == "/proc/self/maps" else b"", 0, r[1]]
            ret = fd
        elif n == 3:  # read
            f = self.files[r[0]]
            chunk = f[1][f[2]:f[2] + r[2]]
            f[2] += len(chunk)
            uc.mem_write(r[1], chunk)
            ret = len(chunk)
        elif n == 4:  # write
            data = bytes(uc.mem_read(r[1], r[2]))
            if self.files[r[0]][0].endswith("cinema_hud.log"):
                self.log.append(data.decode().strip())
            ret = r[2]
        elif n == 6:
            self.files.pop(r[0], None)
        elif n == 192:  # mmap2
            fd = r[4] if r[4] < 0x80000000 else -1
            pa = r[5] << 12
            prot = r[2]
            self.mmaps.append((pa if fd != -1 else None, r[1], prot))
            if fd == -1:
                ret = ANON_BASE
            elif pa == PLANE_PA:
                ret = OSD_VA
            elif pa == PLANE2_PA:
                ret = OSD2_VA
            elif pa == 0x03e34000:
                ret = ENC_VA
            elif pa == 0x04860000:
                ret = FS_VA
            else:
                ret = (-22) & 0xffffffff
        elif n == 263:  # clock_gettime
            uc.mem_write(r[1], struct.pack("<II", self.now_ms // 1000, (self.now_ms % 1000) * 1000000))
        elif n == 120:  # clone: parent path only
            ret = 4242
        uc.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)

    # ---- calls ----
    def call(self, sym_off, *args):
        uc = self.uc
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            uc.reg_write(reg, v & 0xffffffff)
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x100)
        uc.reg_write(UC_ARM_REG_LR, LR_SENT | 1)
        uc.emu_start((MOD_BASE + sym_off) | 1, LR_SENT, count=60_000_000)

    def on(self):
        self.call(self.on_off & ~1, 1)

    def off(self):
        self.call(self.off_off & ~1, 0)

    def fast(self, now):
        self.now_ms = now
        self.call(SYMS["symbols"]["hud_fast"], now)

    def step(self, now):
        self.now_ms = now
        self.call(SYMS["symbols"]["hud_step"], now)

    def keeper_exited(self):
        # struct hud_state at bss+16: magic, on, keeper -> clear keeper as the real thread would
        self.uc.mem_write(self.bss + 16 + 8, b"\0\0\0\0")

    def px(self, x, y, va=OSD_VA):
        return struct.unpack("<H", self.uc.mem_read(va + (y * W + x) * 2, 2))[0]

    def plane(self, va=OSD_VA):
        return bytes(self.uc.mem_read(va, OSD_BYTES))

    def fill_plane(self, value, va=OSD_VA):
        self.uc.mem_write(va, struct.pack("<H", value) * (W * H))

    def status_text(self):
        """The status text the HUD drew last (struct hud_state.drawn.text in BSS)."""
        raw = bytes(self.uc.mem_read(self.bss + 16, 256))
        for key in (b"REC ", b"STBY"):
            k = raw.find(key)
            if k >= 0:
                return raw[k:raw.index(b"\0", k)].decode()
        return None

    def count(self, colour, va=OSD_VA):
        p = self.plane(va)
        c = struct.pack("<H", colour)
        return sum(1 for i in range(0, len(p), 2) if p[i:i + 2] == c)


CFG = dict(FRAME=0, BLINK=1, CINE=2, SOCIAL=3, THIRDS=4, CROSS=5, STATUS=6, RECQ=7)


def cfg(**kw):
    c = [2, 0, 0, 0, 0, 0, 1, 1]          # Status Line "On" (no settings read) unless STATUS=2 is given
    for k, v in kw.items():
        c[CFG[k]] = v
    return c


class T(unittest.TestCase):
    def test_01_header_and_submenu(self):
        c = Cam()
        self.assertEqual(c.magic, 0x444f4d53)
        self.assertEqual(c.name, "Cinema HUD")
        self.assertTrue(c.flags & 4 and c.flags & 32, hex(c.flags))     # RLC1 + SMNU
        self.assertFalse(c.flags & 16)                                    # not an action item
        self.assertEqual(c.nh, 0, "no hooks")
        m, cfg_off, cfg_call, items = c.submenu()
        self.assertEqual(m, 0x554e4d53)
        self.assertEqual(cfg_off, 0)
        self.assertEqual(cfg_call & ~1, SYMS["symbols"]["hud_cfg"] & ~1)
        self.assertEqual([i[0] for i in items], ["Red Frame", "Frame Blink", "Cine Guide", "Social Guide",
                                                 "Rule of Thirds", "Center Cross", "Status Line", "Rec Detect"])
        self.assertEqual(items[2][2], ["Off", "2.39:1", "2.35:1", "4:3"])
        self.assertEqual(items[3][2], ["Off", "1:1", "4:5", "9:16"])
        self.assertEqual([i[1] for i in items], [2, 0, 0, 0, 0, 0, 2, 1])
        self.assertEqual(items[6][2], ["Off", "On", "On + mode"])
        for _, _, opts in items:
            self.assertTrue(2 <= len(opts) <= 6)

    def test_02_reloc_single_vu_word(self):
        c = Cam()
        self.assertEqual(c.libs, ["viewUnified2.so"])
        self.assertEqual(len(c.relocs), 1)
        off, lib, old = c.relocs[0]
        self.assertEqual(off, SYMS["symbols"]["hud_vu_api"])
        self.assertEqual(old, REF_VU + 0x2eddb3)
        live = struct.unpack("<I", c.uc.mem_read(MOD_BASE + off, 4))[0]
        self.assertEqual(live, LIVE_VU + 0x2eddb3)

    def test_03_on_maps_readonly_and_spawns(self):
        c = Cam()
        c.on()
        self.assertIn("hud_keeper 00001092", c.log)
        ro = [(pa, prot) for pa, sz, prot in c.mmaps if pa in (0x03e34000, 0x04860000)]
        self.assertEqual(sorted(ro), [(0x03e34000, 1), (0x04860000, 1)])
        self.assertFalse(c.bad_writes)

    def test_04_no_plane_no_draw_no_query(self):
        c = Cam()
        c.maps_plane = 0
        c.on()
        c.rec = 1
        for t in range(0, 3000, 50):
            c.step(t)
        self.assertEqual(c.isrec_calls, 0, "query only while the movie plane is shown")
        self.assertEqual(c.plane(), b"\0" * OSD_BYTES)
        self.assertFalse(c.bad_writes)

    def test_05_standby_defaults(self):
        c = Cam()
        c.on()
        c.step(1000)
        self.assertGreater(c.isrec_calls, 0)
        self.assertEqual(c.count(RED), 0, "no red frame in standby")
        self.assertEqual(c.px(6, 41), BOXBG, "status box top-left")
        self.assertEqual(c.px(0, 0), 0)
        self.assertIn("hud_plane fe33a000", c.log)
        self.assertFalse(c.bad_writes)

    def test_06_record_frame_medium_and_erase(self):
        c = Cam(cfg(STATUS=0))
        c.on()
        c.step(0)
        c.rec = 1
        c.step(300)
        self.assertIn("hud_rec 00000001", c.log)
        for x, y in ((0, 0), (3, 3), (639, 479), (636, 0), (0, 476), (320, 2)):
            self.assertEqual(c.px(x, y), RED, (x, y))
        self.assertEqual(c.px(4, 4), 0)
        self.assertEqual(c.count(RED), 640 * 480 - 632 * 472)
        c.rec = 0
        c.step(600)
        self.assertIn("hud_rec 00000000", c.log)
        self.assertEqual(c.plane(), b"\0" * OSD_BYTES, "frame fully erased after stop")
        self.assertFalse(c.bad_writes)

    def test_07_thickness_options(self):
        for opt, t in ((1, 2), (2, 4), (3, 8)):
            c = Cam(cfg(FRAME=opt, STATUS=0))
            c.on()
            c.rec = 1
            c.step(0)
            self.assertEqual(c.count(RED), 640 * 480 - (640 - 2 * t) * (480 - 2 * t), opt)
        c = Cam(cfg(FRAME=0, STATUS=0))
        c.on()
        c.rec = 1
        c.step(0)
        self.assertEqual(c.count(RED), 0, "frame Off")

    def test_08_blink(self):
        c = Cam(cfg(BLINK=1, STATUS=0))
        c.on()
        c.rec = 1
        c.step(0)
        self.assertEqual(c.px(0, 0), RED)
        c.step(500)      # (500/500)&1 = 1 -> off phase
        self.assertEqual(c.px(0, 0), 0)
        c.step(1000)
        self.assertEqual(c.px(0, 0), RED)

    def test_09_guides_geometry_and_bounds(self):
        for opt, gid in ((1, 1), (2, 2), (3, 3)):
            c = Cam(cfg(CINE=opt, STATUS=0))
            c.on()
            c.step(0)
            x, y, w, h = guide_rect(gid)
            self.assertEqual(c.px(x, y), WHITE, (opt, x, y))
            self.assertEqual(c.px(x + w - 1, y + h - 1), WHITE)
            self.assertEqual(c.px(x + 2, y + 2), 0, "outline only, 2 px")
            self.assertEqual(c.px(x + w // 2, y + h // 2), 0)
            self.assertFalse(c.bad_writes)
        for opt, gid in ((1, 4), (2, 5), (3, 6)):
            c = Cam(cfg(SOCIAL=opt, STATUS=0))
            c.on()
            c.step(0)
            x, y, w, h = guide_rect(gid)
            self.assertEqual(c.px(x, y), YELLOW, (opt, x, y))
            self.assertEqual(c.px(x + w - 1, y + h - 1), YELLOW)
            self.assertEqual(c.px(x - 1, y + 100), 0)
        self.assertEqual(guide_rect(1), (0, 89, 640, 301))
        self.assertEqual(guide_rect(3), (80, 37, 480, 405))
        self.assertEqual(guide_rect(6), (218, 37, 203, 405))

    def test_10_thirds_and_cross(self):
        c = Cam(cfg(THIRDS=1, CROSS=1, STATUS=0))
        c.on()
        c.step(0)
        self.assertEqual(c.px(213, 100), GREY)
        self.assertEqual(c.px(426, 100), GREY)
        self.assertEqual(c.px(100, 37 + 135), GREY)
        self.assertEqual(c.px(320, 239), WHITE)
        self.assertEqual(c.px(305, 239), WHITE)
        self.assertEqual(c.px(320, 254), WHITE)
        c.set_cfg(cfg(THIRDS=0, CROSS=0, STATUS=0))
        c.step(50)
        self.assertEqual(c.plane(), b"\0" * OSD_BYTES, "turning options off erases them")

    def test_11_status_pro422_fs3d(self):
        c = Cam(cfg())
        c.enc_p422()
        c.fs_page(True)
        c.on()
        c.rec = 1
        c.step(0)
        c.step(65_000)
        # status text is drawn red while recording; decode by checking the log-free way: the box widened
        box_w = 0
        while c.px(6 + box_w, 41) == BOXBG:
            box_w += 1
        text = "REC 01:05  FPS --  P422 4K200 HD194 120P200  FS3D"
        self.assertEqual(box_w, min(len(text), 43) * 6 + 6, box_w)
        self.assertGreater(c.count(RED), 640 * 480 - 632 * 472, "red frame + red REC text")

    def test_12_status_unknown_firmware_and_stock(self):
        c = Cam(cfg())
        c.uc.mem_write(ENC_VA + AVC[0], b"\x11" * 6)
        c.on()
        c.step(0)
        w = 0
        while c.px(6 + w, 41) == BOXBG:
            w += 1
        self.assertEqual(w, len("STBY  FPS --  P422 ?") * 6 + 6)
        c2 = Cam(cfg())
        c2.on()
        c2.step(0)
        w = 0
        while c2.px(6 + w, 41) == BOXBG:
            w += 1
        self.assertEqual(w, len("STBY  FPS --") * 6 + 6, "stock rows: no P422 tag")

    def test_13_busy_overlay_stops_drawing(self):
        c = Cam(cfg(CINE=1))
        c.on()
        c.step(0)
        c.fill_plane(0x222f)        # Sony menu paints the plane opaque
        before = c.plane()
        c.step(50)
        self.assertIn("hud_busy 00000001", c.log)
        self.assertEqual(c.plane(), before, "no pixel written over the menu")
        c.fill_plane(0)
        c.step(100)
        self.assertIn("hud_busy 00000000", c.log)
        x, y, w, h = guide_rect(1)
        self.assertEqual(c.px(x, y), WHITE, "drawing resumes")

    def test_14_rec_detect_off(self):
        c = Cam(cfg(RECQ=0, STATUS=1))
        c.on()
        c.rec = 1
        for t in range(0, 2000, 50):
            c.step(t)
        self.assertEqual(c.isrec_calls, 0)
        self.assertEqual(c.count(RED), 0)
        w = 0
        while c.px(6 + w, 41) == BOXBG:
            w += 1
        self.assertEqual(w, len("REC --  FPS --") * 6 + 6)

    def test_15_off_erases_everything(self):
        c = Cam(cfg(CINE=2, SOCIAL=3, THIRDS=1, CROSS=1, BLINK=0))
        c.on()
        c.rec = 1
        c.step(0)
        self.assertNotEqual(c.plane(), b"\0" * OSD_BYTES)
        c.off()
        self.assertEqual(c.plane(), b"\0" * OSD_BYTES)
        self.assertTrue(any(l.startswith("hud_off") for l in c.log))
        self.assertFalse(c.bad_writes)

    def test_16_off_when_plane_gone_writes_nothing(self):
        c = Cam(cfg(CINE=1))
        c.on()
        c.step(0)
        snap = c.plane()
        c.maps_plane = 0
        c.off()
        self.assertEqual(c.plane(), snap, "unlisted plane is never written")

    def test_17_plane_moves(self):
        c = Cam(cfg(CINE=1, STATUS=0))
        c.on()
        c.step(0)
        snap = c.plane()
        c.maps_plane = PLANE2_PA
        c.step(600)
        self.assertIn("hud_plane fe3d0000", c.log)
        self.assertEqual(c.plane(), snap, "old plane untouched after the move")
        x, y, w, h = guide_rect(1)
        self.assertEqual(c.px(x, y, OSD2_VA), WHITE)

    def test_18_sony_repaint_redrawn(self):
        c = Cam(cfg(CINE=1, STATUS=0))
        c.on()
        c.step(0)
        c.fill_plane(0)
        c.step(50)
        x, y, w, h = guide_rect(1)
        self.assertEqual(c.px(x, y), WHITE)

    def test_19_repeated_on_off(self):
        c = Cam(cfg(CINE=3, THIRDS=1))
        for i in range(10):
            c.keeper_exited()
            c.on()
            c.rec = i & 1
            c.step(i * 1000)
            c.off()
            self.assertEqual(c.plane(), b"\0" * OSD_BYTES, i)
        self.assertEqual(sum(1 for l in c.log if l.startswith("hud_keeper ")), 10)
        self.assertEqual(sum(1 for pa, sz, p in c.mmaps if pa == PLANE_PA), 1, "one own map per PA, reused")
        self.assertFalse(c.bad_writes)

    def test_20_no_second_keeper_while_first_runs(self):
        c = Cam()
        c.on()
        c.off()            # keeper flag still set (thread did not exit in time)
        c.on()
        self.assertEqual(sum(1 for l in c.log if l.startswith("hud_keeper ")), 1)

    def test_21_cfg_callback_logs_only(self):
        c = Cam()
        c.on()
        snap = c.plane()
        c.call(SYMS["symbols"]["hud_cfg"] & ~1, 2)
        self.assertTrue(any(l.startswith("hud_cfg 0002") for l in c.log), c.log)
        self.assertEqual(c.plane(), snap)

    def test_22_fingerprint_mismatch_fails_closed(self):
        c = Cam(cfg(STATUS=1), fingerprint=False)
        c.on()
        self.assertIn("hud_qfp 00000000", c.log)
        c.rec = 1
        for t in range(0, 2000, 50):
            c.step(t)
        self.assertEqual(c.isrec_calls, 0, "never call a function whose bytes are not the 4.04 ones")
        self.assertEqual(c.count(RED), 0)
        w = 0
        while c.px(6 + w, 41) == BOXBG:
            w += 1
        self.assertEqual(w, len("REC --  FPS --") * 6 + 6)

    def test_23_fingerprint_ok_logged(self):
        c = Cam()
        c.on()
        self.assertIn("hud_qfp 00000001", c.log)

    # ---- Record Setting from Sony's settings store (Status Line "On + mode") ----
    def test_24_mode_hd24_shown(self):
        c = Cam(cfg(STATUS=2))
        c.on()
        self.assertIn("hud_bk 00000000", c.log)
        self.assertEqual(sorted(c.bk_calls), sorted([("dsize", ID_FMT), ("dsize", ID_FPS), ("dsize", ID_BR)]))
        c.step(1000)
        self.assertEqual(c.status_text(), "STBY  HD 24p 50M")
        self.assertIn("hud_mode 0001030a", c.log)
        self.assertFalse(c.bad_writes)

    def test_25_all_six_modes(self):
        cases = [({ID_FMT: 6, ID_FPS: 3, ID_BR: 0x0e}, "4K 24p 100M"), ({ID_FMT: 6, ID_FPS: 2, ID_BR: 0x0e}, "4K 30p 100M"),
                 ({ID_FMT: 1, ID_FPS: 3, ID_BR: 0x0a}, "HD 24p 50M"), ({ID_FMT: 1, ID_FPS: 2, ID_BR: 0x0a}, "HD 30p 50M"),
                 ({ID_FMT: 1, ID_FPS: 0, ID_BR: 0x0a}, "HD 60p 50M"), ({ID_FMT: 1, ID_FPS: 4, ID_BR: 0x0e}, "HD 120p 100M")]
        for store, want in cases:
            c = Cam(cfg(STATUS=2))
            c.store = dict(store)
            c.on()
            c.step(1000)
            self.assertEqual(c.status_text(), "STBY  " + want)

    def test_26_unknown_values_never_guessed(self):
        c = Cam(cfg(STATUS=2))
        c.store = {ID_FMT: 2, ID_FPS: 5, ID_BR: 0x33}
        c.on()
        c.step(1000)
        self.assertEqual(c.status_text(), "STBY  -- --")

    def test_27_p422_tag_only_for_current_mode(self):
        c = Cam(cfg(STATUS=2))
        c.store = dict(MODE_4K24)
        c.enc_p422()
        c.on()
        c.step(1000)
        self.assertEqual(c.status_text(), "STBY  4K 24p 100M  P422 200")
        c.enc_stock()
        c.step(2000)
        self.assertEqual(c.status_text(), "STBY  4K 24p 100M")
        c.uc.mem_write(ENC_VA + AVC[0], b"\x11" * 6)       # this mode's row unreadable
        c.step(3000)
        self.assertEqual(c.status_text(), "STBY  4K 24p 100M  P422 ?")

    def test_28_reads_rate_limited_standby_only(self):
        c = Cam(cfg(STATUS=2))
        c.on()
        for t in range(50, 3050, 50):
            c.step(t)
        reads = [x for x in c.bk_calls if x[0] == "read"]
        self.assertEqual(len(reads), 3 * 3, "3 ids once a second")
        c.rec = 1
        c.bk_calls.clear()
        for t in range(3050, 6050, 50):
            c.step(t)
        self.assertEqual([x for x in c.bk_calls if x[0] == "read"], [], "no reads while recording")
        self.assertTrue(c.status_text().startswith("REC 00:0"))
        self.assertTrue(c.status_text().endswith("HD 24p 50M"), "last value kept while recording")

    def test_29_no_reads_while_menu_shown_or_no_plane(self):
        c = Cam(cfg(STATUS=2))
        c.on()
        c.fill_plane(0x123f)          # opaque Sony menu
        for t in range(0, 3000, 50):
            c.step(t)
        self.assertEqual([x for x in c.bk_calls if x[0] == "read"], [])
        c2 = Cam(cfg(STATUS=2))
        c2.maps_plane = 0
        c2.on()
        for t in range(0, 3000, 50):
            c2.step(t)
        self.assertEqual([x for x in c2.bk_calls if x[0] == "read"], [])

    def test_30_status_on_never_touches_libbackup(self):
        c = Cam(cfg(STATUS=1))
        c.on()
        for t in range(0, 3000, 50):
            c.step(t)
        self.assertEqual(c.bk_calls, [])
        self.assertEqual(c.status_text(), "STBY  FPS --")

    def test_31_refused_when_bytes_differ_or_missing(self):
        for kw in (dict(bk_bytes_ok=False), dict(libbackup=False)):
            c = Cam(cfg(STATUS=2), **kw)
            c.on()
            c.step(1000)
            self.assertEqual(c.bk_calls, [], kw)
            self.assertIn("hud_bk 00000001", c.log)
            self.assertEqual(c.status_text(), "STBY  -- --")

    def test_32_refused_when_size_not_one(self):
        c = Cam(cfg(STATUS=2))
        del c.store[ID_BR]
        c.on()
        c.step(1000)
        self.assertIn("hud_bk 00000002", c.log)
        self.assertEqual([x for x in c.bk_calls if x[0] == "read"], [])

    def test_33_three_failed_reads_stop_asking(self):
        c = Cam(cfg(STATUS=2))
        c.on()
        c.bk_fail = True
        for t in range(1000, 8000, 50):
            c.step(t)
        reads = [x for x in c.bk_calls if x[0] == "read"]
        self.assertEqual(len(reads), 9, "3 attempts x 3 ids, then stop")
        self.assertIn("hud_bk_off 00000003", c.log)
        self.assertEqual(c.status_text(), "STBY  -- --")

    def test_34_switching_to_mode_while_on_checks_once(self):
        c = Cam(cfg(STATUS=1))
        c.on()
        self.assertEqual(c.bk_calls, [])
        c.set_cfg(cfg(STATUS=2))
        c.call(SYMS["symbols"]["hud_cfg"], 2)
        c.call(SYMS["symbols"]["hud_cfg"], 2)
        self.assertEqual(len([x for x in c.bk_calls if x[0] == "dsize"]), 3, "checked once")
        c.step(1000)
        self.assertEqual(c.status_text(), "STBY  HD 24p 50M")

    def test_35_setting_change_followed(self):
        c = Cam(cfg(STATUS=2))
        c.on()
        c.step(1000)
        c.store = dict(MODE_4K24)
        c.step(1500)
        self.assertEqual(c.status_text(), "STBY  HD 24p 50M", "not re-read within a second")
        c.step(2000)
        self.assertEqual(c.status_text(), "STBY  4K 24p 100M")
        self.assertIn("hud_mode 0006030e", c.log)


    # ---- wipe follower (camera 2026-12-16: Sony repaints the plane, everything blinked) ----
    def test_36_wipe_follow_restores_every_combination(self):
        combos = [dict(FRAME=f, CINE=cn, SOCIAL=so, THIRDS=th, CROSS=cr, STATUS=st)
                  for f in (1, 2, 3) for cn in (0, 1, 2, 3) for so in (0, 1, 2, 3)
                  for th, cr, st in ((1, 1, 1), (0, 0, 0), (1, 0, 1))]
        for kw in combos:
            c = Cam(cfg(**kw))
            c.on()
            c.rec = 1
            c.step(0)
            c.step(100)
            want = c.plane()
            c.osd_writes = 0
            for t in (110, 120, 130):
                c.fast(t)
            self.assertEqual(c.osd_writes, 0, f"intact: nothing written {kw}")
            c.fill_plane(0)                          # Sony wipes the whole plane
            c.fast(140)
            self.assertEqual(c.plane(), want, f"wipe: exact redraw {kw}")
            c.osd_writes = 0
            c.fast(150)
            self.assertEqual(c.osd_writes, 0, f"after redraw: intact again {kw}")
            self.assertFalse(c.bad_writes)

    def test_37_each_element_alone_is_followed(self):
        for kw in (dict(FRAME=3), dict(CINE=3), dict(SOCIAL=3), dict(THIRDS=1), dict(CROSS=1), dict(STATUS=1)):
            base = dict(FRAME=0, STATUS=0)
            base.update(kw)
            c = Cam(cfg(**base))
            c.on()
            c.rec = 1
            c.step(0)
            want = c.plane()
            self.assertNotEqual(want, b"\0" * OSD_BYTES, kw)
            c.fill_plane(0)
            c.fast(10)
            self.assertEqual(c.plane(), want, kw)

    def test_38_no_redraw_behind_menu_or_when_off(self):
        c = Cam(cfg(THIRDS=1))
        c.on()
        c.step(0)
        c.fill_plane(0x123f)                         # Sony menu
        c.step(50)                                   # busy detected, drawn forgotten
        c.osd_writes = 0
        c.fast(60)
        self.assertEqual(c.osd_writes, 0)
        c.fill_plane(0)
        c.step(100)                                  # menu gone: normal step draws again
        c.off()
        c.fill_plane(0)
        c.osd_writes = 0
        c.fast(200)
        self.assertEqual(c.osd_writes, 0, "OFF: nothing redrawn")

    def test_39_wipe_counter_logged(self):
        c = Cam(cfg(THIRDS=1))
        c.on()
        c.step(1)
        t = 1
        for i in range(1100):                        # ~11 s of 10 ms checks, Sony wipes every 4th
            t += 10
            if i % 4 == 0:
                c.fill_plane(0)
            if i % 5 == 0:
                c.step(t)
            else:
                c.fast(t)
        lines = [l for l in c.log if l.startswith("hud_wipes ")]
        self.assertEqual(len(lines), 1, c.log)
        v = int(lines[0].split()[1], 16)
        self.assertGreater(v >> 16, 100)             # wipes redrawn in the window
        self.assertGreater(v & 0xffff, 700)          # 10 ms checks in the window


    # ---- one-shot OSD buffer diagnostic (experimental 2026-12-17) ----
    def test_40_osd_diag_once_read_only(self):
        c = Cam(cfg(THIRDS=1))
        c.on()
        c.step(0)
        c.step(1000)
        self.assertFalse([l for l in c.log if l.startswith("od_")], "not before 3 s")
        c.step(3100)
        od = [l for l in c.log if l.startswith("od_")]
        self.assertEqual(len([l for l in od if l.split()[0] in ("od_b", "od_p", "od_a")]), 120, od[:10])
        for tag in ("od_nzb", "od_nzp", "od_nza", "od_shb", "od_sha", "od_t", "od_chg"):
            self.assertEqual(sum(1 for l in od if l.split()[0] == tag), 1, tag)
        nb = [(pa, prot) for pa, sz, prot in c.mmaps if pa in (PLANE_PA - 0x96000, PLANE_PA + 0x96000)]
        self.assertEqual(sorted(nb), [(PLANE_PA - 0x96000, 1), (PLANE_PA + 0x96000, 1)], "neighbours read-only")
        self.assertFalse(c.bad_writes)
        n = len(c.log)
        c.step(7000)
        c.step(20000)
        self.assertFalse([l for l in c.log[n:] if l.startswith("od_")], "once per ON")

    def test_41_osd_diag_waits_behind_menu(self):
        c = Cam(cfg(THIRDS=1))
        c.on()
        c.step(0)
        c.fill_plane(0x123f)                         # Sony menu up
        c.step(50)
        c.step(3200)
        self.assertFalse([l for l in c.log if l.startswith("od_")], "never behind a menu")


if __name__ == "__main__":
    unittest.main(verbosity=2)
