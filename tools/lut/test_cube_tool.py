#!/usr/bin/env python3
"""Tests for cube_tool.py: parsing, malformed-input rejection, resampling, S-Log3 preview LUT, .a7lut packing."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cube_tool as ct  # noqa: E402


def identity(n, title=""):
    m = n - 1
    rows = [f"{r / m:.6f} {g / m:.6f} {b / m:.6f}" for b in range(n) for g in range(n) for r in range(n)]
    head = [f'TITLE "{title}"'] if title else []
    return "\n".join(head + [f"LUT_3D_SIZE {n}"] + rows) + "\n"


class Parse(unittest.TestCase):
    def test_identity_ok(self):
        c = ct.parse("# comment\n" + identity(5, "id"))
        self.assertEqual((c.size, c.title, len(c.data)), (5, "id", 125))
        self.assertEqual(c.at(4, 0, 0), (1.0, 0.0, 0.0))

    def test_rejections(self):
        good = identity(2)
        bad = {
            "missing size": "\n".join(good.splitlines()[1:]),
            "too few rows": "\n".join(good.splitlines()[:-1]),
            "too many rows": good + "0 0 0\n",
            "non numeric": good.replace("1.000000 1.000000 1.000000", "1 x 1"),
            "nan": good.replace("1.000000 1.000000 1.000000", "nan 1 1"),
            "inf": good.replace("1.000000 1.000000 1.000000", "inf 1 1"),
            "two values": good.replace("1.000000 1.000000 1.000000", "1 1"),
            "out of range": good.replace("1.000000 1.000000 1.000000", "2 1 1"),
            "size 1": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 1"),
            "size 66": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 66"),
            "size text": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE two"),
            "1D": "LUT_1D_SIZE 2\n0 0 0\n1 1 1\n",
            "duplicate": "LUT_3D_SIZE 2\n" + good,
            "keyword after data": good + "TITLE \"x\"\n",
            "unknown keyword": "FOO 1\n" + good,
            "unquoted title": "TITLE x\n" + good,
            "domain": "DOMAIN_MAX 2 2 2\n" + good,
            "domain inverted": "DOMAIN_MIN 1 1 1\nDOMAIN_MAX 0 0 0\n" + good,
            "empty": "",
        }
        for name, text in bad.items():
            with self.assertRaises(ct.CubeError, msg=name):
                ct.parse(text)

    def test_size_limit(self):
        with self.assertRaises(ct.CubeError):
            ct.parse("#" * (ct.MAX_FILE + 1))

    def test_binary_file(self):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "b.cube").write_bytes(b"\xff\xfe\x00LUT")
        with self.assertRaises(ct.CubeError):
            ct.load(d / "b.cube")

    def test_round_trip(self):
        c = ct.parse(identity(9, "rt"))
        c2 = ct.parse(ct.dumps(c))
        self.assertEqual(c2.size, 9)
        for a, b in zip(c.data, c2.data):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=6)


class Resample(unittest.TestCase):
    def test_identity_stays_identity(self):
        c = ct.parse(identity(17))
        for n in (2, 5, 33):
            r = ct.resample(c, n)
            m = n - 1
            for b in range(n):
                for g in range(n):
                    for rr in range(n):
                        for x, y in zip(r.at(rr, g, b), (rr / m, g / m, b / m)):
                            self.assertAlmostEqual(x, y, places=5)

    def test_bad_size(self):
        with self.assertRaises(ct.CubeError):
            ct.resample(ct.parse(identity(3)), 70)


class SLog3(unittest.TestCase):
    def test_curve_points(self):
        # S-Log3: 18% grey at code 420/1023, black (0.0) at 95/1023
        self.assertAlmostEqual(ct.slog3_to_lin(420 / 1023), 0.18, places=6)
        self.assertAlmostEqual(ct.slog3_to_lin(95 / 1023), 0.0, places=6)

    def test_white_point_preserved(self):
        m = ct.M_SG3C_TO_709
        for row in m:
            self.assertAlmostEqual(sum(row), 1.0, places=6)    # D65 white maps to white

    def test_grey_ramp_neutral_and_monotonic(self):
        c = ct.make_slog3(17)
        prev = -1
        for i in range(17):
            r, g, b = c.at(i, i, i)
            self.assertAlmostEqual(r, g, places=6)
            self.assertAlmostEqual(g, b, places=6)
            self.assertGreaterEqual(r, prev)
            prev = r
            self.assertTrue(0.0 <= r <= 1.0)

    def test_mid_grey(self):
        r, g, b = ct.slog3_to_709(420 / 1023, 420 / 1023, 420 / 1023)
        self.assertAlmostEqual(r, ct.rec709_oetf(0.18), places=3)   # ~0.409

    def test_valid_cube_output(self):
        c = ct.parse(ct.dumps(ct.make_slog3(9)))
        self.assertEqual(c.size, 9)


class Pack(unittest.TestCase):
    def test_round_trip_5_slots(self):
        cubes = [ct.parse(identity(5, f"slot{i}")) for i in range(5)]
        blob = ct.pack(cubes, 5)
        self.assertEqual(len(blob), 16 + 5 * (32 + 6 * 125))
        out = ct.unpack(blob)
        self.assertEqual([c.title for c in out], [f"slot{i}" for i in range(5)])
        for x, y in zip(out[2].data[7], cubes[2].data[7]):
            self.assertAlmostEqual(x, y, places=4)

    def test_slot_limits(self):
        with self.assertRaises(ct.CubeError):
            ct.pack([], 5)
        with self.assertRaises(ct.CubeError):
            ct.pack([ct.parse(identity(2))] * 6, 5)

    def test_corruption_detected(self):
        blob = bytearray(ct.pack([ct.parse(identity(3))], 3))
        blob[40] ^= 1
        with self.assertRaises(ct.CubeError):
            ct.unpack(bytes(blob))
        with self.assertRaises(ct.CubeError):
            ct.unpack(bytes(blob[:20]))
        with self.assertRaises(ct.CubeError):
            ct.unpack(b"XXXX" + bytes(blob[4:]))

    def test_resampled_on_pack(self):
        out = ct.unpack(ct.pack([ct.parse(identity(9))], 17))
        self.assertEqual(out[0].size, 17)


class Cli(unittest.TestCase):
    def test_cli_flow(self):
        d = pathlib.Path(tempfile.mkdtemp())
        tool = [sys.executable, str(HERE / "cube_tool.py")]
        subprocess.run(tool + ["slog3", str(d / "s.cube"), "--size", "9"], check=True)
        subprocess.run(tool + ["validate", str(d / "s.cube")], check=True, capture_output=True)
        subprocess.run(tool + ["resample", str(d / "s.cube"), str(d / "r.cube"), "--size", "5"], check=True)
        subprocess.run(tool + ["pack", str(d / "p.a7lut"), str(d / "s.cube"), str(d / "r.cube"), "--size", "5"],
                       check=True)
        self.assertEqual(len(ct.unpack((d / "p.a7lut").read_bytes())), 2)
        (d / "bad.cube").write_text("LUT_3D_SIZE 2\n0 0 0\n")
        r = subprocess.run(tool + ["validate", str(d / "bad.cube")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("ERROR", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
