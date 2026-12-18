#!/usr/bin/env python3
"""Unicorn tests for CinemaHUD.mod (ILCE-7M3 4.04, experimental GPU postRender renderer).

Emulates: syscalls (open/read/write/close/mmap2/nanosleep/clock_gettime/rt_sigprocmask/clone), /proc/self/maps,
the read-only movie OSD plane (640x480 RGBA4444, mapped UC_PROT_READ to prove zero /dev/mem writes),
WrapperSettingUtil::isMovieRecording, GraphicsEngine::sys_getInstance/postRender, ux_get_canvas,
ux_set_scissor, ux_begin_scene, ux_end_scene, and GraphicsContext3DOGL::fillRect.
"""
import json
import pathlib
import struct
import unittest

from unicorn import (
    Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR, UC_HOOK_CODE,
    UC_HOOK_MEM_WRITE_PROT, UC_PROT_READ, UC_PROT_EXEC, UC_PROT_ALL,
)
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
    UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

HERE = pathlib.Path(__file__).resolve().parent
MOD = HERE / "build" / "CinemaHUD.mod"
SYMS = json.loads((HERE / "build" / "symbols.json").read_text())

MOD_BASE, STACK_TOP = 0x50000000, 0x50400000
ANON_BASE = 0x52000000           # keeper stack (mmap anon)
OSD_VA, OSD2_VA = 0x51000000, 0x51200000
GFXENG_VA = 0x54000000           # emulated ux::gfxeng::GraphicsEngine instance
CANVAS_VA = 0x54010000           # emulated GraphicsContext3DOGL instance

LIVE_VU, REF_VU = 0x18000000, 0x1436c000
LIVE_OBJ, REF_OBJ = 0x19000000, 0x062c0000

ISREC = LIVE_VU + 0x2eddb2
ISREC_FP = bytes.fromhex("80b5162200af0323bde8804071f60dbb")

OBJ_GET_INST   = LIVE_OBJ + 0x5e1078
OBJ_POSTRENDER = LIVE_OBJ + 0x5e1426
OBJ_GET_CANVAS = LIVE_OBJ + 0x60dfb0
OBJ_SET_SCISS  = LIVE_OBJ + 0x611fb4
OBJ_BEGIN_SC   = LIVE_OBJ + 0x6120e8
OBJ_END_SC     = LIVE_OBJ + 0x61211e
OBJ_FILL_RECT  = LIVE_OBJ + 0x812344

POSTRENDER_FP = bytes.fromhex("90f83132b0b5054600af9bb1d0f82c32")

LR_SENT = 0x500ff000
PLANE_PA, PLANE2_PA = 0xfe33a000, 0xfe3d0000
OSD_BYTES = 640 * 480 * 2
W, H = 640, 480
COL_RED = (255, 0, 0, 255)
COL_YELLOW = (255, 232, 0, 255)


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
    def __init__(self, cfg=None, isrec_fp=True, postrender_fp=True, existing_cb=0, in_scene=0):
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
            if lname == "viewUnified2.so":
                bias.append(LIVE_VU - lo)
            elif lname == "libObj.so":
                bias.append(LIVE_OBJ - lo)
            else:
                bias.append(0)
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
        # OSD buffers mapped READ-ONLY to guarantee zero /dev/mem writes!
        for va in (OSD_VA, OSD2_VA):
            uc.mem_map(va, 0x100000, UC_PROT_READ)
        uc.mem_map(GFXENG_VA, 0x1000, UC_PROT_ALL)
        uc.mem_map(CANVAS_VA, 0x1000, UC_PROT_ALL)
        uc.mem_map(LIVE_VU + 0x2ed000, 0x2000, UC_PROT_READ | UC_PROT_EXEC)
        for pg in (0x5e1000, 0x60d000, 0x611000, 0x612000, 0x812000):
            uc.mem_map(LIVE_OBJ + pg, 0x1000, UC_PROT_READ | UC_PROT_EXEC)

        uc.mem_write(MOD_BASE, bytes(code))
        uc.mem_write(ISREC, ISREC_FP if isrec_fp else b"\x70\x47" * 8)
        uc.mem_write(OBJ_POSTRENDER, POSTRENDER_FP if postrender_fp else b"\x70\x47" * 8)
        uc.mem_write(GFXENG_VA + 0x22c, struct.pack("<I", existing_cb))
        uc.mem_write(CANVAS_VA + 0x404, bytes([in_scene]))
        uc.mem_write(LR_SENT & ~0xfff, b"\0")

        self.bss = MOD_BASE + SYMS["symbols"]["__smod_bss"]
        self.set_cfg(cfg or self.defaults())
        self.maps_plane = PLANE_PA
        self.rec = 0
        self.isrec_calls = 0
        self.log = []
        self.mmaps = []
        self.files = {}
        self.sleeps = 0
        self.next_fd = 10
        self.bad_writes = []
        self.osd_writes = 0
        self.now_ms = 0
        self.gfx_events = []      # ("scissor", ...), ("begin", ...), ("end",), ("rect", color, rect)
        self.gfxeng_null = False
        self.canvas_null = False

        uc.hook_add(UC_HOOK_INTR, self._svc)
        uc.hook_add(UC_HOOK_CODE, self._isrec, begin=ISREC, end=ISREC + 1)
        for fn_addr in (OBJ_GET_INST, OBJ_GET_CANVAS, OBJ_SET_SCISS, OBJ_BEGIN_SC, OBJ_END_SC, OBJ_FILL_RECT):
            uc.hook_add(UC_HOOK_CODE, self._obj_api, begin=fn_addr, end=fn_addr + 1)
        uc.hook_add(UC_HOOK_MEM_WRITE_PROT, self._wr_prot)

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

    def set_osd_opaque(self, opaque):
        """Fill the emulated OSD buffer with transparent or opaque Sony menu pixels."""
        self.uc.mem_protect(OSD_VA, 0x100000, UC_PROT_ALL)
        px = struct.pack("<H", 0x222f if opaque else 0x0000)
        self.uc.mem_write(OSD_VA, px * (W * H))
        self.uc.mem_protect(OSD_VA, 0x100000, UC_PROT_READ)

    def _wr_prot(self, uc, access, addr, size, value, ud):
        if OSD_VA <= addr < OSD_VA + OSD_BYTES or OSD2_VA <= addr < OSD2_VA + OSD_BYTES:
            self.osd_writes += 1
        else:
            self.bad_writes.append(addr)
        return False

    def _isrec(self, uc, addr, size, ud):
        self.isrec_calls += 1
        uc.reg_write(UC_ARM_REG_R0, self.rec)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _obj_api(self, uc, addr, size, ud):
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r3 = uc.reg_read(UC_ARM_REG_R3)
        if addr == OBJ_GET_INST:
            uc.reg_write(UC_ARM_REG_R0, 0 if self.gfxeng_null else GFXENG_VA)
        elif addr == OBJ_GET_CANVAS:
            uc.reg_write(UC_ARM_REG_R0, 0 if self.canvas_null else CANVAS_VA)
        elif addr == OBJ_SET_SCISS:
            x = struct.unpack("<h", struct.pack("<H", r0 & 0xffff))[0]
            y = struct.unpack("<h", struct.pack("<H", r1 & 0xffff))[0]
            self.gfx_events.append(("scissor", x, y, r2 & 0xffff, r3 & 0xffff))
        elif addr == OBJ_BEGIN_SC:
            self.gfx_events.append(("begin", r0))
        elif addr == OBJ_END_SC:
            self.gfx_events.append(("end",))
        elif addr == OBJ_FILL_RECT:
            assert r0 == CANVAS_VA, f"fillRect bad canvas {r0:#x}"
            col = tuple(uc.mem_read(r1, 4))
            rect = struct.unpack("<hhhh", uc.mem_read(r2, 8))
            self.gfx_events.append(("rect", col, rect))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _maps(self):
        lines = [
            "00008000-00100000 r-xp 00000000 1f:00 1 /usr/bin/im.elf",
            "40000000-40096000 rw-s 22a80000 00:05 2 /dev/stream",
        ]
        if self.maps_plane:
            lines.append("4a000000-4a096000 rw-s %08x 00:05 3 /dev/mem" % self.maps_plane)
        lines.append("4b000000-4b096000 r--s fe500000 00:05 3 /dev/mem")
        return ("\n".join(lines) + "\n").encode()

    def _svc(self, uc, intno, ud):
        r = [uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                      UC_ARM_REG_R4, UC_ARM_REG_R5)]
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
            ret = len(data)
        elif n == 6:  # close
            self.files.pop(r[0], None)
            ret = 0
        elif n == 192:  # mmap2
            length, prot, flags, fd, pgoff = r[1], r[2], r[3], r[4], r[5]
            if flags & 0x20:  # MAP_ANONYMOUS
                ret = ANON_BASE
            else:
                pa = pgoff << 12
                self.mmaps.append((pa, length, prot))
                ret = OSD_VA if pa == PLANE_PA else OSD2_VA
        elif n == 162:  # nanosleep
            self.sleeps += 1
            ret = 0
        elif n == 263:  # clock_gettime
            uc.mem_write(r[1], struct.pack("<II", self.now_ms // 1000, (self.now_ms % 1000) * 1000000))
            ret = 0
        elif n == 120:  # clone (must NEVER be called now that CinemaHUD is threadless)
            self.clone_calls = getattr(self, "clone_calls", 0) + 1
            ret = 4242
        elif n == 175:  # rt_sigprocmask
            ret = 0
        uc.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)

    def call(self, sym, *args):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 64)
        for i, a in enumerate(args):
            uc.reg_write([UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3][i], a & 0xffffffff)
        uc.reg_write(UC_ARM_REG_LR, LR_SENT | 1)
        addr = MOD_BASE + SYMS["symbols"][sym]
        uc.emu_start(addr | 1, LR_SENT, count=200000)
        assert not self.bad_writes, f"bad writes: {[hex(x) for x in self.bad_writes]}"
        assert self.osd_writes == 0, f"unexpected /dev/mem OSD write! count={self.osd_writes}"
        return uc.reg_read(UC_ARM_REG_R0)

    def post_render(self):
        """Simulate Sony's GraphicsEngine::postRender calling our registered callback if enabled."""
        en = self.uc.mem_read(GFXENG_VA + 0x231, 1)[0]
        cb = struct.unpack("<I", self.uc.mem_read(GFXENG_VA + 0x22c, 4))[0]
        if not en or not cb:
            return False
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 64)
        uc.reg_write(UC_ARM_REG_LR, LR_SENT | 1)
        uc.emu_start(cb | 1, LR_SENT, count=200000)
        assert not self.bad_writes, f"bad writes: {[hex(x) for x in self.bad_writes]}"
        assert self.osd_writes == 0, f"unexpected /dev/mem OSD write! count={self.osd_writes}"
        return True

    def ge_slot(self):
        cb = struct.unpack("<I", self.uc.mem_read(GFXENG_VA + 0x22c, 4))[0]
        en = self.uc.mem_read(GFXENG_VA + 0x231, 1)[0]
        return cb, en


class TestCinemaHudGpu(unittest.TestCase):
    def test_01_header_submenu_relocs(self):
        c = Cam()
        self.assertEqual(c.name, "Cinema HUD")
        self.assertEqual(c.nh, 0)  # zero .text hooks!
        self.assertEqual(len(c.relocs), 8)
        libs = [lib for _, lib, _ in c.relocs]
        self.assertEqual(libs.count("viewUnified2.so"), 1)
        self.assertEqual(libs.count("libObj.so"), 7)
        m, cfg_off, cfg_call, items = c.submenu()
        self.assertEqual(m, 0x554e4d53)
        self.assertEqual(cfg_off, 0)
        self.assertEqual([lbl for lbl, _, _ in items], ["Red Frame", "Frame Blink", "Social Guide"])

    def test_02_register_and_unregister_postrender(self):
        c = Cam()
        c.call("hud_life", 1)
        cb, en = c.ge_slot()
        expected_cb = (MOD_BASE + SYMS["symbols"]["hud_post_render_cb"]) | 1
        hub_page = cb & ~0xfff
        self.assertEqual(cb & 0xfff, 0x41)
        self.assertEqual(struct.unpack("<I", c.uc.mem_read(hub_page, 4))[0], 0x31485250)  # "PRH1"
        self.assertEqual(struct.unpack("<I", c.uc.mem_read(hub_page + 8, 4))[0], expected_cb)
        self.assertEqual(en, 1)
        self.assertTrue(any("hud_prfp 00000001" in x for x in c.log), c.log)
        self.assertTrue(any("hud_pr_reg" in x for x in c.log))
        # Turn OFF and toggle ON/OFF repeatedly: hub stays at [ge+0x22c] (never NULL -> avoids blx 0 race),
        # while slot 0 is cleared to 0 on OFF (so mlv2_core load_code() can safely reload/zero BSS!) and restored on ON.
        for _ in range(3):
            c.call("hud_life", 0)
            self.assertEqual(c.ge_slot(), (cb, 1))
            self.assertEqual(struct.unpack("<I", c.uc.mem_read(hub_page + 8, 4))[0], 0)
            c.gfx_events.clear()
            c.post_render()
            self.assertEqual(c.gfx_events, [])
            # Simulate mlv2_core zeroing BSS on re-ON!
            c.uc.mem_write(MOD_BASE + c.code_size + 16, b"\x00" * 256)
            c.call("hud_life", 1)
            self.assertEqual(c.ge_slot(), (cb, 1))
            self.assertEqual(struct.unpack("<I", c.uc.mem_read(hub_page + 8, 4))[0], expected_cb)

    def test_03_bad_postrender_fingerprint_fails_closed(self):
        c = Cam(postrender_fp=False)
        c.call("hud_life", 1)
        self.assertEqual(c.ge_slot(), (0, 0))
        self.assertTrue(any("hud_prfp 00000000" in x for x in c.log), c.log)

    def test_04_chains_with_existing_callback(self):
        # Put a valid Thumb stub (bx lr = 0x4770) as an existing mod's postRender callback
        prev_cb = LIVE_OBJ + 0x60d100
        self.addCleanup(lambda: None)
        c = Cam(existing_cb=prev_cb | 1)
        c.uc.mem_write(prev_cb, b"\x70\x47")
        prev_hits = []
        c.uc.hook_add(UC_HOOK_CODE, lambda uc, addr, sz, ud: prev_hits.append(addr),
                      begin=prev_cb, end=prev_cb + 1)
        c.call("hud_life", 1)
        cb, en = c.ge_slot()
        self.assertEqual(cb & 0xfff, 0x41)
        self.assertEqual(en, 1)
        c.post_render()
        self.assertEqual(len(prev_hits), 1)
        # Turn OFF: hub stays at [ge+0x22c] (still forwards to prev_cb, slot 0 cleared to 0, never writes NULL)
        c.call("hud_life", 0)
        self.assertEqual(c.ge_slot(), (cb, 1))
        prev_hits.clear(); c.gfx_events.clear()
        c.post_render()
        self.assertEqual(len(prev_hits), 1)
        self.assertEqual(c.gfx_events, [])

    def test_05_red_frame_rec_and_standby(self):
        c = Cam(cfg=[2, 0, 0], in_scene=0)  # Medium (4px) Red Frame, no blink, no social
        c.call("hud_life", 1)
        # Standby: rec = 0 -> nothing drawn
        c.rec = 0
        c.call("hud_step", 100)
        self.assertEqual(c.mmaps[0][2], 1)  # PROT_READ only!
        c.gfx_events.clear()
        self.assertTrue(c.post_render())
        self.assertEqual(c.gfx_events, [])

        # Recording: rec = 1 -> 4 red border rects wrapped in scissor + begin_scene(NULL) + end_scene
        c.rec = 1
        c.call("hud_step", 400)
        c.gfx_events.clear()
        self.assertTrue(c.post_render())
        self.assertEqual(c.gfx_events[0], ("scissor", 0, 0, 640, 480))
        self.assertEqual(c.gfx_events[1], ("begin", 0))
        self.assertEqual(c.gfx_events[-1], ("end",))
        rects = [e for e in c.gfx_events if e[0] == "rect"]
        self.assertEqual(rects, [
            ("rect", COL_RED, (0, 0, 640, 4)),
            ("rect", COL_RED, (0, 476, 640, 4)),
            ("rect", COL_RED, (0, 4, 4, 472)),
            ("rect", COL_RED, (636, 4, 4, 472)),
        ])

    def test_06_in_scene_already_active_skips_begin_end(self):
        c = Cam(cfg=[1, 0, 0], in_scene=1)  # Thin (2px) Red Frame, already in scene
        c.call("hud_life", 1)
        c.rec = 1
        c.call("hud_step", 100)
        c.gfx_events.clear()
        self.assertTrue(c.post_render())
        self.assertEqual(c.gfx_events[0], ("scissor", 0, 0, 640, 480))
        self.assertFalse(any(e[0] in ("begin", "end") for e in c.gfx_events))
        rects = [e for e in c.gfx_events if e[0] == "rect"]
        self.assertEqual(len(rects), 4)
        self.assertEqual(rects[0], ("rect", COL_RED, (0, 0, 640, 2)))

    def test_07_frame_blink_and_thicknesses(self):
        c = Cam(cfg=[3, 1, 0], in_scene=0)  # Thick (8px), Blink ON
        c.call("hud_life", 1)
        c.rec = 1
        c.now_ms = 100
        c.call("hud_step", 100)  # 100/500 = 0 -> visible
        c.gfx_events.clear()
        c.post_render()
        rects = [e for e in c.gfx_events if e[0] == "rect"]
        self.assertEqual(rects[0], ("rect", COL_RED, (0, 0, 640, 8)))

        c.now_ms = 600
        c.call("hud_step", 600)  # 600/500 = 1 -> blink off
        c.gfx_events.clear()
        c.post_render()
        self.assertEqual(c.gfx_events, [])

    def test_08_social_guides_and_combined(self):
        for opt, gid in ((1, 4), (2, 5), (3, 6)):
            c = Cam(cfg=[2, 0, opt], in_scene=0)
            c.call("hud_life", 1)
            c.rec = 1
            c.call("hud_step", 100)
            c.gfx_events.clear()
            c.post_render()
            rects = [e for e in c.gfx_events if e[0] == "rect"]
            self.assertEqual(len(rects), 8)  # 4 yellow social + 4 red frame
            gx, gy, gw, gh = guide_rect(gid)
            self.assertEqual(rects[0], ("rect", COL_YELLOW, (gx, gy, gw, 2)))
            self.assertEqual(rects[1], ("rect", COL_YELLOW, (gx, gy + gh - 2, gw, 2)))
            self.assertEqual(rects[4], ("rect", COL_RED, (0, 0, 640, 4)))

    def test_09_overlay_busy_and_photo_mode_suppress_draw(self):
        c = Cam(cfg=[2, 0, 1], in_scene=0)
        c.call("hud_life", 1)
        c.rec = 1
        c.set_osd_opaque(True)
        c.call("hud_step", 100)
        c.gfx_events.clear()
        c.post_render()
        self.assertEqual(c.gfx_events, [])

        c.set_osd_opaque(False)
        c.call("hud_step", 200)
        c.gfx_events.clear()
        c.post_render()
        self.assertEqual(len([e for e in c.gfx_events if e[0] == "rect"]), 8)

        # Leave movie mode (no /dev/mem plane) -> stops drawing immediately
        c.maps_plane = 0
        c.call("hud_step", 800)
        c.gfx_events.clear()
        c.post_render()
        self.assertEqual(c.gfx_events, [])

    def test_10_bad_isrec_fp_suppresses_red_frame_only(self):
        c = Cam(cfg=[2, 0, 1], isrec_fp=False)
        c.call("hud_life", 1)
        c.rec = 1
        c.call("hud_step", 100)
        self.assertEqual(c.isrec_calls, 0)
        c.gfx_events.clear()
        c.post_render()
        rects = [e for e in c.gfx_events if e[0] == "rect"]
        self.assertEqual(len(rects), 4)
        self.assertTrue(all(r[1] == COL_YELLOW for r in rects))

    def test_11_periodic_pr_log_and_zero_threads(self):
        c = Cam(cfg=[2, 0, 1], in_scene=1)
        c.call("hud_life", 1)
        self.assertEqual(getattr(c, "clone_calls", 0), 0)
        c.now_ms = 100
        c.post_render()
        c.now_ms = 120
        c.post_render()
        c.now_ms = 10200
        c.call("hud_step", 10200)
        self.assertTrue(any("hud_pr 00020002" in x for x in c.log), c.log)
        self.assertTrue(any("hud_pr_sc 00000002" in x for x in c.log), c.log)
        self.assertEqual(getattr(c, "clone_calls", 0), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
