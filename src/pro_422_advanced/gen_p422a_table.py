#!/usr/bin/env python3
"""Generate p422a_table.h for Pro 422 Advanced: per-mode, per-option encoder rows (+ v7h on HD 59.94p only).

Every byte string here comes from either the 4.04 stock rows or a combination already camera-verified in
Pro 422 Bitrate (docs/PRO_422_BITRATE.md). HRD (from gen_v7h_table.py, create_imola_enc_start_param 0x639f16b2):
  br  = bitrate / 64            NalBitRate = (0x2fae + 1) * 2^(6 + c1)      NalCpbSize = (0x31974 + 1) * 2^(4 + c2)
  c1 07 -> 100.0 Mb/s cap, 08 -> 200.0 Mb/s cap;    c2 05 -> 104 Mbit CPB, 06 -> 208 Mbit CPB.
Each option sets br, c1 and c2 together so the bitrate never exceeds the HRD cap it is paired with.

Options and evidence:
  "422 100M"  br/c1/c2 = the stock 100M rows (68201700/07/05, 97 Mb/s); only profile + descriptor change. NOT camera-tested.
  "422 150M"  46c32300/08/06 (4K only)  camera-verified 2026-12-08..10 (150.9 / 151.6 Mb/s)
  "422 194M"  d1402e00/08/06 (HD only)  camera-verified (HD 24/30/60: 100-162 Mb/s VBR)
  "422 200M"  08af2f00/08/06 (4K, 120p) camera-verified (4K 201-203 Mb/s, 120p 198.8-199.8 Mb/s)
  "194M+v7h"  HD 59.94p 194M + the 168 v7h oversampling blocks: camera-verified 2026-12-10 (power cycle after ON)
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
V7H_BASE = HERE.parents[2] / "research/tenbit/hd_60p_c16_fev7h_422_200m/m3c16_fev7h_base.c"
OUT = HERE / "p422a_table.h"
FORBIDDEN = {0x6433ccac, 0x635d6106, 0x63957d66, 0x63957fe2, 0x63957624, 0x63689922}

R100 = ("68201700", "07", "05")
R150 = ("46c32300", "08", "06")
R194 = ("d1402e00", "08", "06")
R200 = ("08af2f00", "08", "06")

# mode key, menu label, (avc va, stock, 422), (br va, stock), (c1 va, stock), (c2 va, stock), (ch va, stock, 422),
# options [(label, rate or None (stock), v7h)], default option index
MODES = [
    ("4k24", "4K 24p", (0x63e34209, "643301000507", "7a3302010406"), (0x63e3421c, "68201700"),
     (0x63e34220, "07"), (0x63e34228, "05"), (0x63e38a94, "000101030507", "010201030406"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 150M", R150, 0), ("422 200M", R200, 0)], 3),
    ("4k30", "4K 30p", (0x63e34079, "643301000507", "7a3302010406"), (0x63e3408c, "68201700"),
     (0x63e34090, "07"), (0x63e34098, "05"), (0x63e389f4, "000101030507", "010201030406"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 150M", R150, 0), ("422 200M", R200, 0)], 3),
    ("hd24", "HD 24p", (0x63e345f1, "642901000507", "7a2902010406"), (0x63e34604, "c1eb0b00"),
     (0x63e34608, "06"), (0x63e34610, "04"), (0x63e38c24, "000101030507", "010201030406"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 194M", R194, 0)], 2),
    ("hd30", "HD 30p", (0x63e34529, "642901000507", "7a2902010406"), (0x63e3453c, "c1eb0b00"),
     (0x63e34540, "06"), (0x63e34548, "04"), (0x63e38bd4, "000101030507", "010201030406"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 194M", R194, 0)], 2),
    ("hd60", "HD 60p", (0x63e34461, "642a01000507", "7a2a02010406"), (0x63e34474, "c1eb0b00"),
     (0x63e34478, "06"), (0x63e34480, "04"), (0x63e38b84, "000101030507", "010201030406"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 194M", R194, 0), ("194M+v7h", R194, 1)], 3),
    ("hd120", "HD 120p", (0x63e342d1, "643301000107", "7a3302010006"), (0x63e342e4, "68201700"),
     (0x63e342e8, "07"), (0x63e342f0, "05"), (0x63e38ae4, "000101020107", "010201020006"),
     [("Stock", None, 0), ("422 100M", R100, 0), ("422 200M", R200, 0)], 2),
]

# ---- v7h blocks (same parse as gen_v7h_table.py) ----
DROP_VAS = {0x6433cd5e, 0x6404d242}
src = re.sub(r"/\*.*?\*/", "", V7H_BASE.read_text(), flags=re.S)
arr = {m.group(1): bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", m.group(2))).hex()
       for m in re.finditer(r"static const u8 (\w+)\[\d+\]\s*=\s*\{([^}]*)\}", src)}
v7h = []
for m in re.finditer(r'\{"(\w+)",\s*0x([0-9a-fA-F]+)u,\s*(\d+),\s*(\w+),\s*(\w+)\}', src):
    va = int(m.group(2), 16)
    if va in DROP_VAS:
        continue
    v7h.append((m.group(1), va, arr[m.group(4)], arr[m.group(5)]))
assert len(v7h) == 168, len(v7h)

# ---- blocks with variant lists (variant 0 = stock) ----
blocks = []          # (name, va, [variant hex...])
mode_blk = []        # per mode: 5 block indices
opt_var = []         # per mode: per option: 5 variant indices
for key, label, avc, br, c1, c2, ch, opts, dflt in MODES:
    specs = [("avc", avc[0], avc[1], lambda r, a=avc: a[2]),
             ("br", br[0], br[1], lambda r: r[0]),
             ("c1", c1[0], c1[1], lambda r: r[1]),
             ("c2", c2[0], c2[1], lambda r: r[2]),
             ("ch", ch[0], ch[1], lambda r, c=ch: c[2])]
    idx = []
    per_opt = [[0] * 5 for _ in opts]
    for k, (bn, va, stock, fn) in enumerate(specs):
        variants = [stock]
        for oi, (_, rate, _) in enumerate(opts):
            want = stock if rate is None else fn(rate)
            assert len(want) == len(stock), (key, bn)
            if want not in variants:
                variants.append(want)
            per_opt[oi][k] = variants.index(want)
        idx.append(len(blocks))
        blocks.append((f"{key}_{bn}", va, variants))
    mode_blk.append(idx)
    opt_var.append(per_opt)
V7H_FIRST = len(blocks)
for name, va, s, t in v7h:
    blocks.append((name, va, [s, t]))
assert len(blocks) == 30 + 168

# ---- checks: no forbidden address, no overlap ----
spans = []
for name, va, vs in blocks:
    n = len(vs[0]) // 2
    assert all(len(v) // 2 == n for v in vs)
    for f in FORBIDDEN:
        assert not (va <= f < va + n), f"forbidden {name}"
    spans.append((va, va + n, name))
spans.sort()
for (a0, a1, n0), (b0, b1, n1) in zip(spans, spans[1:]):
    assert a1 <= b0, f"overlap {n0} {n1}"

pool = bytearray()
rows = []
for name, va, vs in blocks:
    off = len(pool)
    for v in vs:
        pool += bytes.fromhex(v)
    rows.append(f"    {{ 0x{va:08x}u, {off:4d}u, {len(vs[0]) // 2:2d}u, {len(vs)}u }}, /* {name} */")
MAX_LEN = max(len(vs[0]) // 2 for _, _, vs in blocks)


def carr(b):
    return "\n".join("    " + ", ".join(f"0x{x:02x}" for x in b[i:i + 16]) + "," for i in range(0, len(b), 16))


opt_rows = []
for mi, (key, label, *_rest) in enumerate(MODES):
    opts = MODES[mi][7]
    for oi in range(4):
        if oi < len(opts):
            v = opt_var[mi][oi]
            opt_rows.append(f"    {{ {{ {', '.join(map(str, v))} }}, {opts[oi][2]}u }}, /* {key} {opts[oi][0]} */")
        else:
            opt_rows.append(f"    {{ {{ 0, 0, 0, 0, 0 }}, 0u }}, /* {key} (unused) */")

OUT.write_text(f"""/* AUTO-GENERATED by gen_p422a_table.py — do not edit by hand.
 * Pro 422 Advanced: 30 per-mode encoder blocks (with variants) + 168 v7h blocks = {len(blocks)} blocks, pool {len(pool)} B.
 * Variant 0 of every block is the 4.04 stock bytes. No pointers (SMOD v2 -fpie clean).
 */
#pragma once
#include <stdint.h>

#define P4A_N_BLOCKS  {len(blocks)}
#define P4A_N_MODES   {len(MODES)}
#define P4A_MAX_OPTS  4
#define P4A_V7H_FIRST {V7H_FIRST}
#define P4A_MAX_LEN   {MAX_LEN}
#define P4A_POOL      {len(pool)}

typedef struct {{ uint32_t va; uint16_t off; uint8_t len; uint8_t nvar; }} p4a_blk_t;   /* variant k at off + k*len */
typedef struct {{ uint8_t var[5]; uint8_t v7h; }} p4a_opt_t;

static const p4a_blk_t P4A_BLK[P4A_N_BLOCKS] = {{
{chr(10).join(rows)}
}};

static const uint8_t P4A_POOLB[P4A_POOL] = {{
{carr(pool)}
}};

/* Block indices of each mode: avc, br, c1, c2, ch. */
static const uint8_t P4A_MODE_BLK[P4A_N_MODES][5] = {{
{chr(10).join("    { " + ", ".join(map(str, m)) + " }," for m in mode_blk)}
}};

static const uint8_t P4A_NOPT[P4A_N_MODES] = {{ {", ".join(str(len(m[7])) for m in MODES)} }};
static const uint8_t P4A_DEFAULT[P4A_N_MODES] = {{ {", ".join(str(m[8]) for m in MODES)} }};

static const p4a_opt_t P4A_OPT[P4A_N_MODES * P4A_MAX_OPTS] = {{
{chr(10).join(opt_rows)}
}};
""")

# submenu spec for the build script
import json
(HERE / "p422a_submenu.json").write_text(json.dumps(
    [f"{m[1]}:{m[8]}:" + "|".join(o[0] for o in m[7]) for m in MODES], indent=1))
print(f"wrote {OUT.name}: {len(blocks)} blocks, pool {len(pool)} B; v7h first {V7H_FIRST}")
