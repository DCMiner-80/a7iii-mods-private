#!/usr/bin/env python3
"""C (cinema_shutter.h, built for the host) vs. Python (shutter_angle.py) on every angle x rate, plus spot values."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shutter_angle as sa  # noqa: E402

HDR = HERE.parents[1] / "src" / "cinema_common" / "cinema_shutter.h"
C_SRC = r"""
#include <stdio.h>
#include "cinema_shutter.h"
int main(void) {
    static const unsigned rates[] = { 1000, 2000, 4000, 8000, 15000, 23976, 24000, 25000, 29970, 30000, 50000,
                                      59940, 100000, 119880, 240000, 999, 240001 };
    for (unsigned r = 0; r < sizeof rates / sizeof rates[0]; r++)
        for (unsigned a = 0; a <= 3610; a += 5) {
            cs_pick_t p = cs_pick(rates[r], a);
            printf("%u %u %d %u %u\n", rates[r], a, p.ok, p.den, p.eff_x10);
        }
    return 0;
}
"""


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "t.c").write_text(C_SRC)
        subprocess.run(["cc", "-O2", "-Wall", "-Werror", "-I", str(HDR.parent), "-o", str(d / "t"), str(d / "t.c")],
                       check=True)
        cls.rows = [tuple(map(int, l.split())) for l in
                    subprocess.run([str(d / "t")], check=True, capture_output=True, text=True).stdout.split("\n") if l]

    def test_c_equals_python(self):
        self.assertGreater(len(self.rows), 10000)
        for r, a, ok, den, eff in self.rows:
            self.assertEqual((ok, den, eff), sa.pick(r, a), (r, a))

    def test_never_over_360(self):
        for r, a, ok, den, eff in self.rows:
            if ok:
                self.assertLessEqual(eff, 3600)
                self.assertGreaterEqual(1000 * den * 1000, r * 1000)   # exposure 1/den <= 1 frame

    def test_spot_values(self):
        # 180 deg at 23.976 -> 1/48 ideal; nominal 1/50 (172.6) is closer than 1/40 (215.8)
        self.assertEqual(sa.pick(23976, 1800), (1, 50, 1726))
        self.assertEqual(sa.pick(29970, 1800), (1, 60, 1798))
        self.assertEqual(sa.pick(59940, 1800), (1, 125, 1726))
        self.assertEqual(sa.pick(119880, 1800), (1, 250, 1726))
        self.assertEqual(sa.pick(23976, 3600), (1, 25, 3453))
        self.assertEqual(sa.pick(23976, 1728), (1, 50, 1726))
        self.assertEqual(sa.pick(119880, 450), (1, 1000, 432))

    def test_invalid(self):
        for r, a in ((999, 1800), (240001, 1800), (23976, 0), (23976, 3601)):
            self.assertEqual(sa.pick(r, a), (0, 0, 0))

    def test_all_presets_all_rates(self):
        for r in sa.RATES_MILLI:
            for a in sa.ANGLES_X10:
                ok, den, eff = sa.pick(r, a)
                self.assertEqual(ok, 1, (r, a))

    def test_cli(self):
        out = subprocess.run([sys.executable, str(HERE / "shutter_angle.py"), "--all"], check=True,
                             capture_output=True, text=True).stdout
        self.assertEqual(len(out.strip().split("\n")), 1 + len(sa.RATES_MILLI) * len(sa.ANGLES_X10))


if __name__ == "__main__":
    unittest.main(verbosity=2)
