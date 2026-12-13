#!/usr/bin/env python3
"""Offline .cube LUT tools for the A7 III MODS Cinema Update (desktop only; nothing here runs on the camera).

Commands:
  validate FILE...                 strict check of a 3D .cube file; prints size, domain, value range
  resample IN OUT --size N         trilinear resample to N^3 (2..65), written as .cube
  slog3 OUT [--size 33]            generate an approximate S-Log3/S-Gamut3.Cine -> Rec.709 preview LUT from the
                                   published S-Log3 curve and gamut primaries (math only, no Sony LUT data)
  pack OUT FILE... [--size 17]     bundle 1..5 LUTs into slots of a binary .a7lut file (format below)

LUT monitoring on the camera is NOT implemented: no display-only path was proven (docs/CINEMA_UPDATE_RESEARCH.md §6).
.a7lut is a proposed container for a future display-only consumer:
  header 16 B: "A7LT" | u8 version=1 | u8 size N | u8 slots | u8 0 | u32 payload bytes | u32 CRC-32 of payload
  per slot:    32 B NUL-padded title, then N^3 RGB triplets as u16 little-endian 0..65535, R fastest (.cube order)
"""
import argparse
import math
import struct
import sys
import zlib
from pathlib import Path

MAX_FILE = 8 * 1024 * 1024      # 65^3 lines of text is ~6 MB
MIN_SIZE, MAX_SIZE = 2, 65
MAX_SLOTS = 5


class CubeError(ValueError):
    pass


class Cube:
    def __init__(self, size, data, title="", dmin=(0.0, 0.0, 0.0), dmax=(1.0, 1.0, 1.0)):
        self.size, self.data, self.title, self.dmin, self.dmax = size, data, title, dmin, dmax

    def at(self, r, g, b):
        return self.data[r + self.size * (g + self.size * b)]

    def sample(self, x, y, z):
        """Trilinear sample at normalised input 0..1 (inputs are clamped)."""
        n = self.size - 1
        out = [0.0, 0.0, 0.0]
        fx, fy, fz = (min(max(v, 0.0), 1.0) * n for v in (x, y, z))
        x0, y0, z0 = (min(int(v), n - 1) for v in (fx, fy, fz))
        dx, dy, dz = fx - x0, fy - y0, fz - z0
        for i, wx in ((0, 1 - dx), (1, dx)):
            for j, wy in ((0, 1 - dy), (1, dy)):
                for k, wz in ((0, 1 - dz), (1, dz)):
                    w = wx * wy * wz
                    if w:
                        v = self.at(x0 + i, y0 + j, z0 + k)
                        out[0] += w * v[0]
                        out[1] += w * v[1]
                        out[2] += w * v[2]
        return tuple(out)


def _floats(parts, n, line_no, what):
    if len(parts) != n:
        raise CubeError(f"line {line_no}: {what} needs {n} numbers, got {len(parts)}")
    try:
        v = tuple(float(p) for p in parts)
    except ValueError:
        raise CubeError(f"line {line_no}: {what} is not numeric")
    if not all(math.isfinite(x) for x in v):
        raise CubeError(f"line {line_no}: {what} is not finite")
    return v


def parse(text, name="<cube>"):
    if len(text) > MAX_FILE:
        raise CubeError(f"{name}: larger than {MAX_FILE} bytes")
    size, title, dmin, dmax = None, "", (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    seen, data = set(), []
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        key = parts[0].upper()
        if key[0].isalpha():
            if data:
                raise CubeError(f"line {line_no}: keyword {key} after table data")
            if key in seen:
                raise CubeError(f"line {line_no}: duplicate {key}")
            seen.add(key)
            if key == "TITLE":
                t = line[5:].strip()
                if not (len(t) >= 2 and t[0] == t[-1] == '"'):
                    raise CubeError(f"line {line_no}: TITLE must be quoted")
                title = t[1:-1]
            elif key == "LUT_3D_SIZE":
                if len(parts) != 2 or not parts[1].isdigit():
                    raise CubeError(f"line {line_no}: bad LUT_3D_SIZE")
                size = int(parts[1])
                if not MIN_SIZE <= size <= MAX_SIZE:
                    raise CubeError(f"line {line_no}: LUT_3D_SIZE {size} outside {MIN_SIZE}..{MAX_SIZE}")
            elif key == "LUT_1D_SIZE":
                raise CubeError(f"line {line_no}: 1D LUTs are not supported")
            elif key == "DOMAIN_MIN":
                dmin = _floats(parts[1:], 3, line_no, "DOMAIN_MIN")
            elif key == "DOMAIN_MAX":
                dmax = _floats(parts[1:], 3, line_no, "DOMAIN_MAX")
            else:
                raise CubeError(f"line {line_no}: unknown keyword {key}")
            continue
        data.append(_floats(parts, 3, line_no, "table row"))
    if size is None:
        raise CubeError(f"{name}: missing LUT_3D_SIZE")
    if len(data) != size ** 3:
        raise CubeError(f"{name}: expected {size ** 3} rows, got {len(data)}")
    if any(hi <= lo for lo, hi in zip(dmin, dmax)):
        raise CubeError(f"{name}: DOMAIN_MAX must be above DOMAIN_MIN")
    if dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
        raise CubeError(f"{name}: only the 0..1 domain is supported")
    for i, v in enumerate(data):
        if any(x < -0.5 or x > 1.5 for x in v):
            raise CubeError(f"{name}: row {i} value {v} outside -0.5..1.5")
    return Cube(size, data, title, dmin, dmax)


def load(path):
    p = Path(path)
    if p.stat().st_size > MAX_FILE:
        raise CubeError(f"{p}: larger than {MAX_FILE} bytes")
    try:
        text = p.read_text(encoding="ascii")
    except UnicodeDecodeError:
        raise CubeError(f"{p}: not ASCII text")
    return parse(text, str(p))


def dumps(cube):
    out = []
    if cube.title:
        out.append(f'TITLE "{cube.title}"')
    out.append(f"LUT_3D_SIZE {cube.size}")
    out += [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in cube.data]
    return "\n".join(out) + "\n"


def resample(cube, size):
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise CubeError(f"size {size} outside {MIN_SIZE}..{MAX_SIZE}")
    n = size - 1
    data = [cube.sample(r / n, g / n, b / n) for b in range(size) for g in range(size) for r in range(size)]
    return Cube(size, data, cube.title)


# ---- S-Log3 / S-Gamut3.Cine -> Rec.709 (approximate preview) ----
SG3C = ((0.766, 0.275), (0.225, 0.800), (0.089, -0.087))
REC709 = ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060))
D65 = (0.3127, 0.3290)


def _inv3(m):
    a, b, c = m[0]; d, e, f = m[1]; g, h, i = m[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]


def _mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def rgb_to_xyz(prim, white):
    cols = [[x / y, 1.0, (1 - x - y) / y] for x, y in prim]
    m = [[cols[c][r] for c in range(3)] for r in range(3)]
    wx, wy = white
    w = [wx / wy, 1.0, (1 - wx - wy) / wy]
    s = [sum(_inv3(m)[r][k] * w[k] for k in range(3)) for r in range(3)]
    return [[m[r][c] * s[c] for c in range(3)] for r in range(3)]


M_SG3C_TO_709 = _mul(_inv3(rgb_to_xyz(REC709, D65)), rgb_to_xyz(SG3C, D65))


def slog3_to_lin(x):
    """Sony S-Log3 decode (published formula), code value 0..1 (full range of 10-bit /1023) -> scene linear."""
    if x >= 171.2102946929 / 1023.0:
        return (10.0 ** ((x * 1023.0 - 420.0) / 261.5)) * (0.18 + 0.01) - 0.01
    return (x * 1023.0 - 95.0) * 0.01125000 / (171.2102946929 - 95.0)


def _tone(x, w=8.0):
    return x * (1 + x / (w * w)) / (1 + x) if x > 0 else 0.0


_GAIN = None


def _gain():
    """Pre-gain so scene mid grey 0.18 stays 0.18 after the tone curve."""
    global _GAIN
    if _GAIN is None:
        lo, hi = 0.1, 10.0
        for _ in range(80):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if _tone(0.18 * mid) < 0.18 else (lo, mid)
        _GAIN = (lo + hi) / 2
    return _GAIN


def rec709_oetf(l):
    l = min(max(l, 0.0), 1.0)
    return 4.5 * l if l < 0.018 else 1.099 * l ** 0.45 - 0.099


def slog3_to_709(r, g, b):
    lin = [slog3_to_lin(v) for v in (r, g, b)]
    rgb = [sum(M_SG3C_TO_709[i][k] * lin[k] for k in range(3)) for i in range(3)]
    k = _gain()
    return tuple(rec709_oetf(_tone(max(v, 0.0) * k)) for v in rgb)


def make_slog3(size=33):
    n = size - 1
    data = [slog3_to_709(r / n, g / n, b / n) for b in range(size) for g in range(size) for r in range(size)]
    return Cube(size, data, "A7III S-Log3 SGamut3.Cine to Rec709 (approx preview)")


# ---- .a7lut container ----
def pack(cubes, size=17):
    if not 1 <= len(cubes) <= MAX_SLOTS:
        raise CubeError(f"1..{MAX_SLOTS} LUTs per pack, got {len(cubes)}")
    payload = bytearray()
    for c in cubes:
        c2 = c if c.size == size else resample(c, size)
        payload += c2.title.encode("ascii", "replace")[:31].ljust(32, b"\0")
        for v in c2.data:
            payload += struct.pack("<3H", *(int(round(min(max(x, 0.0), 1.0) * 65535)) for x in v))
    hdr = b"A7LT" + struct.pack("<BBBBII", 1, size, len(cubes), 0, len(payload), zlib.crc32(payload))
    return hdr + bytes(payload)


def unpack(blob):
    if len(blob) < 16 or blob[:4] != b"A7LT":
        raise CubeError("not an .a7lut file")
    ver, size, slots, _z, n, crc = struct.unpack_from("<BBBBII", blob, 4)
    if ver != 1 or not MIN_SIZE <= size <= MAX_SIZE or not 1 <= slots <= MAX_SLOTS:
        raise CubeError("bad .a7lut header")
    payload = blob[16:]
    if len(payload) != n or n != slots * (32 + 6 * size ** 3) or zlib.crc32(payload) != crc:
        raise CubeError("bad .a7lut payload (length or CRC)")
    out, p = [], 0
    for _ in range(slots):
        title = payload[p:p + 32].split(b"\0")[0].decode("ascii")
        p += 32
        data = [tuple(x / 65535 for x in struct.unpack_from("<3H", payload, p + 6 * i)) for i in range(size ** 3)]
        p += 6 * size ** 3
        out.append(Cube(size, data, title))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate"); v.add_argument("files", nargs="+")
    r = sub.add_parser("resample"); r.add_argument("inp"); r.add_argument("out"); r.add_argument("--size", type=int, required=True)
    s = sub.add_parser("slog3"); s.add_argument("out"); s.add_argument("--size", type=int, default=33)
    k = sub.add_parser("pack"); k.add_argument("out"); k.add_argument("files", nargs="+"); k.add_argument("--size", type=int, default=17)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validate":
            for f in a.files:
                c = load(f)
                flat = [x for v3 in c.data for x in v3]
                print(f"OK {f}: size {c.size}, title {c.title!r}, values {min(flat):.4f}..{max(flat):.4f}")
        elif a.cmd == "resample":
            Path(a.out).write_text(dumps(resample(load(a.inp), a.size)))
        elif a.cmd == "slog3":
            if not MIN_SIZE <= a.size <= MAX_SIZE:
                raise CubeError(f"size {a.size} outside {MIN_SIZE}..{MAX_SIZE}")
            Path(a.out).write_text(dumps(make_slog3(a.size)))
        elif a.cmd == "pack":
            Path(a.out).write_bytes(pack([load(f) for f in a.files], a.size))
    except (CubeError, OSError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
