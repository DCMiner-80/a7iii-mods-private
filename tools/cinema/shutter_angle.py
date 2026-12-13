#!/usr/bin/env python3
"""Shutter angle calculator for the A7 III (same rules as src/cinema_common/cinema_shutter.h).

    exposure = angle / (360 * capture_fps)

Usage:
  shutter_angle.py 23.976               table for all presets at 23.976p
  shutter_angle.py 119.88 --angle 180   one value
  shutter_angle.py --all                every preset x every A7 III movie / S&Q capture rate

For S&Q give the CAPTURE rate (e.g. S&Q 120 fps recorded to 24p -> 119.88), not the playback rate.
Only Sony's nominal 1/3-stop shutter values 1/8000..1/4 are considered, and never one longer than a frame.
"""
import argparse

DENS = [8000, 6400, 5000, 4000, 3200, 2500, 2000, 1600, 1250, 1000, 800, 640, 500, 400, 320, 250,
        200, 160, 125, 100, 80, 60, 50, 40, 30, 25, 20, 15, 13, 10, 8, 6, 5, 4]
ANGLES_X10 = [450, 900, 1440, 1728, 1800, 2160, 2700, 3600]
DEFAULT_ANGLE_X10 = 1800
# A7 III NTSC movie rates and S&Q capture rates (milli-fps).
RATES_MILLI = [1000, 2000, 4000, 8000, 15000, 23976, 29970, 59940, 119880]


def angle_x10(fps_milli, den):
    n, d = 3600 * fps_milli, 1000 * den
    return (n + d // 2) // d


def pick(fps_milli, req_x10):
    """-> (ok, den, eff_x10). Same tie rule as the C code: equal distance -> shorter exposure."""
    if not (1000 <= fps_milli <= 240000) or not (0 < req_x10 <= 3600):
        return (0, 0, 0)
    best = None
    for den in DENS:
        eff = angle_x10(fps_milli, den)
        if eff > 3600:
            continue
        dist = abs(eff - req_x10)
        if best is None or dist < best[0] or (dist == best[0] and eff < best[2]):
            best = (dist, den, eff)
    return (1, best[1], best[2]) if best else (0, 0, 0)


def fmt(x10):
    return f"{x10 // 10}.{x10 % 10}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fps", nargs="?", type=float, help="capture frame rate, e.g. 23.976")
    ap.add_argument("--angle", type=float, help="one angle in degrees (default: all presets)")
    ap.add_argument("--all", action="store_true", help="every preset x every A7 III capture rate")
    a = ap.parse_args()
    rates = RATES_MILLI if a.all else [round(a.fps * 1000)] if a.fps else None
    if not rates:
        ap.error("give a frame rate or --all")
    angles = [round(a.angle * 10)] if a.angle else ANGLES_X10
    print(f"{'fps':>8} {'angle':>7} {'shutter':>8} {'effective':>9}")
    for r in rates:
        for ax in angles:
            ok, den, eff = pick(r, ax)
            sh = f"1/{den}" if ok else "-"
            print(f"{r / 1000:8.3f} {fmt(ax):>7} {sh:>8} {fmt(eff) if ok else '-':>9}")


if __name__ == "__main__":
    main()
