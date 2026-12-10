#!/usr/bin/env python3
"""Generate p422_blocks.h: 30 NTSC Pro 422 encoder blocks + 168 v7h APS-C oversampled 1080p 59.94p blocks (198 total)."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
V7H_BASE = HERE.parents[2] / "research/tenbit/hd_60p_c16_fev7h_422_200m/m3c16_fev7h_base.c"
OUT = HERE / "p422_blocks.h"

# 30 proven NTSC Pro 422 encoder blocks (6 modes: 4K24/30 @150M, HD24/30/60 @194M, HD120 @200M)
PRO422_BLOCKS = [
    # 1. XAVC S 4K 24p 100M -> High 4:2:2 10-bit @ 150M
    ("4k24_avc", 0x63e34209, "643301000507", "7a3302010406"),
    ("4k24_br",  0x63e3421c, "68201700",     "46c32300"),
    ("4k24_c1",  0x63e34220, "07",           "08"),
    ("4k24_c2",  0x63e34228, "05",           "06"),
    ("4k24_ch",  0x63e38a94, "000101030507", "010201030406"),
    # 2. XAVC S 4K 30p 100M -> High 4:2:2 10-bit @ 150M
    ("4k30_avc", 0x63e34079, "643301000507", "7a3302010406"),
    ("4k30_br",  0x63e3408c, "68201700",     "46c32300"),
    ("4k30_c1",  0x63e34090, "07",           "08"),
    ("4k30_c2",  0x63e34098, "05",           "06"),
    ("4k30_ch",  0x63e389f4, "000101030507", "010201030406"),
    # 3. XAVC S HD 24p 50M -> High 4:2:2 10-bit @ 194M
    ("hd24_avc", 0x63e345f1, "642901000507", "7a2902010406"),
    ("hd24_br",  0x63e34604, "c1eb0b00",     "d1402e00"),
    ("hd24_c1",  0x63e34608, "06",           "08"),
    ("hd24_c2",  0x63e34610, "04",           "06"),
    ("hd24_ch",  0x63e38c24, "000101030507", "010201030406"),
    # 4. XAVC S HD 30p 50M -> High 4:2:2 10-bit @ 194M
    ("hd30_avc", 0x63e34529, "642901000507", "7a2902010406"),
    ("hd30_br",  0x63e3453c, "c1eb0b00",     "d1402e00"),
    ("hd30_c1",  0x63e34540, "06",           "08"),
    ("hd30_c2",  0x63e34548, "04",           "06"),
    ("hd30_ch",  0x63e38bd4, "000101030507", "010201030406"),
    # 5. XAVC S HD 60p 50M -> High 4:2:2 10-bit @ 194M
    ("hd60_avc", 0x63e34461, "642a01000507", "7a2a02010406"),
    ("hd60_br",  0x63e34474, "c1eb0b00",     "d1402e00"),
    ("hd60_c1",  0x63e34478, "06",           "08"),
    ("hd60_c2",  0x63e34480, "04",           "06"),
    ("hd60_ch",  0x63e38b84, "000101030507", "010201030406"),
    # 6. XAVC S HD 120p 100M -> High 4:2:2 10-bit @ 200M
    ("hd120_avc",0x63e342d1, "643301000107", "7a3302010006"),
    ("hd120_br", 0x63e342e4, "68201700",     "08af2f00"),
    ("hd120_c1", 0x63e342e8, "07",           "08"),
    ("hd120_c2", 0x63e342f0, "05",           "06"),
    ("hd120_ch", 0x63e38ae4, "000101020107", "010201020006"),
]

# Parse v7h base blocks (drop K2-only diagnostic flags 0x6433cd5e & 0x6404d242)
DROP_VAS = {0x6433cd5e, 0x6404d242}
FORBIDDEN = {0x6433ccac, 0x635d6106, 0x63957d66, 0x63957fe2, 0x63957624, 0x63689922}

src = re.sub(r"/\*.*?\*/", "", V7H_BASE.read_text(), flags=re.S)
arr = {m.group(1): bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", m.group(2))).hex()
       for m in re.finditer(r"static const u8 (\w+)\[\d+\]\s*=\s*\{([^}]*)\}", src)}
v7h_blocks = []
for m in re.finditer(r'\{"(\w+)",\s*0x([0-9a-fA-F]+)u,\s*(\d+),\s*(\w+),\s*(\w+)\}', src):
    name, va, n, s_nm, t_nm = m.group(1), int(m.group(2), 16), int(m.group(3)), m.group(4), m.group(5)
    if va in DROP_VAS:
        continue
    assert len(arr[s_nm]) // 2 == n and len(arr[t_nm]) // 2 == n
    v7h_blocks.append((name, va, arr[s_nm], arr[t_nm]))

# 4K 24p/30p rate (default 200M, camera-verified 2026-12-10: 201-203 Mb/s, 0 drops; 150 = previous default).
# HRD math (create_imola_enc_start_param 0x639f16b2): br = bps/64 (-1); NalBitRate = (0x2fae+1)*2^(6+c1);
# NalCpbSize = (0x31974+1)*2^(4+c2).  c1=08 -> 200.00M cap, c1=09 -> 400.00M cap; c2=06 -> 208 Mbit, c2=07 -> 416 Mbit.
import argparse
_ap = argparse.ArgumentParser()
_ap.add_argument("--4k-rate", dest="rate4k", type=int, choices=(150, 200, 240), default=200)
_args = _ap.parse_args()
RATE4K = {
    150: ("46c32300", "08", "06"),   # camera-verified 150.9 / 151.6 Mb/s
    200: ("08af2f00", "08", "06"),   # exact bytes camera-verified on HD 120p (199.8 Mb/s, same 249 Mpx/s Imola load)
    240: ("6f383900", "09", "07"),   # experimental: HRD cap 400M / CPB 416 Mbit
}[_args.rate4k]
if _args.rate4k != 150:
    _ov = {"br": RATE4K[0], "c1": RATE4K[1], "c2": RATE4K[2]}
    PRO422_BLOCKS = [
        (n, va, s, _ov[n.split("_")[1]] if n.startswith(("4k24_", "4k30_")) and n.split("_")[1] in _ov else t)
        for (n, va, s, t) in PRO422_BLOCKS
    ]

all_blocks = PRO422_BLOCKS + v7h_blocks
assert len(all_blocks) == 30 + 168 == 198, len(all_blocks)

# Check no overlaps and no forbidden addresses
spans = []
for name, va, sh, th in all_blocks:
    n = len(sh) // 2
    assert len(th) // 2 == n
    for fb in FORBIDDEN:
        assert not (va <= fb < va + n), f"Forbidden VA hit: {name} {hex(va)}"
    spans.append((va, va + n, name))
spans.sort()
for (a0, a1, n0), (b0, b1, n1) in zip(spans, spans[1:]):
    assert a1 <= b0, f"Overlap: {n0} ({hex(a0)}..{hex(a1)}) vs {n1} ({hex(b0)}..{hex(b1)})"

stock_buf = bytearray()
target_buf = bytearray()
rows = []
max_len = 0
for name, va, sh, th in all_blocks:
    sb, tb = bytes.fromhex(sh), bytes.fromhex(th)
    off = len(stock_buf)
    stock_buf += sb
    target_buf += tb
    max_len = max(max_len, len(sb))
    rows.append(f"    {{ 0x{va:08x}u, {off:4d}u, {len(sb):2d}u, 0u }}, /* {name} */")

def fmt_bytes(b):
    lines = []
    for i in range(0, len(b), 16):
        lines.append("    " + ", ".join(f"0x{x:02x}" for x in b[i:i+16]) + ",")
    return "\n".join(lines)

out = f"""/* AUTO-GENERATED by gen_v7h_table.py — do not edit by hand.
 * 30 NTSC Pro 422 encoder blocks + 168 v7h APS-C 2x2 oversampled 1080p 59.94p blocks = {len(all_blocks)} blocks, {len(stock_buf)} bytes.
 * Zero pointers -> zero ABS32 relocations (SMOD v2 -fpie clean).
 */
#pragma once
#include <stdint.h>

#define N_BLOCKS     {len(all_blocks)}
#define TOTAL_BYTES  {len(stock_buf)}
#define MAX_BLK_LEN  {max_len}

typedef struct {{
    uint32_t va;
    uint16_t off;
    uint8_t  len;
    uint8_t  pad;
}} p422_block_t;

static const p422_block_t BLK[N_BLOCKS] = {{
{chr(10).join(rows)}
}};

static const uint8_t STOCK_BYTES[TOTAL_BYTES] = {{
{fmt_bytes(stock_buf)}
}};

static const uint8_t TARGET_BYTES[TOTAL_BYTES] = {{
{fmt_bytes(target_buf)}
}};
"""
OUT.write_text(out)
print(f"Wrote {OUT.name}: {len(all_blocks)} blocks, {len(stock_buf)} bytes, max_len={max_len}, 4K rate={_args.rate4k}M")
