#!/usr/bin/env python3
"""Read-only A7 III (FW 4.04) RAM log fetcher & ERR 25 diagnostic tool.

Works with ANY installed pack (Android APK, main pack, or cinema-update) — does NOT flash,
install, modify, or delete anything on the camera.

Usage:
  macOS:   sudo .venv/bin/python fetch_camera_logs.py
  Windows: .\\.venv\\Scripts\\python.exe fetch_camera_logs.py   (Admin PowerShell)
  Offline: python3 fetch_camera_logs.py --analyze path/to/film_sims_3d.log
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parent
RUNNER_PATH = REPO_ROOT / "experimental" / "cinema_update" / "run_a7m3_ram_test.py"
RTOS_FILL = 0xAAAAAAAA


def _popcount32(v: int) -> int:
    return bin(v & 0xFFFFFFFF).count("1")


def analyze_fs3d_log(text: str) -> list[str]:
    """Decode Film Sims 3D install_refused / region_busy / dump lines into a concise diagnosis."""
    out: list[str] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    busy_pa: int | None = None
    dump_words: dict[int, int] = {}

    for ln in lines:
        parts = ln.split()
        if len(parts) == 2 and parts[0] in ("install_refused", "region_busy", "fill_maxbits",
                                            "kit_trip", "kit_trip_pa", "kit_trip_word",
                                            "not_quiet", "not_quiet_pa", "sig_fail_a0",
                                            "sig_fail_b2", "sig_fail_ec0"):
            out.append(f"  {ln}")
            if parts[0] == "region_busy":
                try:
                    busy_pa = int(parts[1], 16)
                except ValueError:
                    pass
        elif len(parts) == 10 and parts[0] == "dump":
            try:
                base_pa = int(parts[1], 16)
                for i, tok in enumerate(parts[2:]):
                    dump_words[base_pa + i * 4] = int(tok, 16)
            except ValueError:
                pass

    if busy_pa is not None:
        w = dump_words.get(busy_pa)
        if w is not None:
            bits = 0 if w == 0 else _popcount32(w ^ RTOS_FILL)
            prev_w = dump_words.get(busy_pa - 4)
            next_w = dump_words.get(busy_pa + 4)
            prev_b = None if prev_w is None else (0 if prev_w == 0 else _popcount32(prev_w ^ RTOS_FILL))
            next_b = None if next_w is None else (0 if next_w == 0 else _popcount32(next_w ^ RTOS_FILL))
            out.append(
                f"  --> PA 0x{busy_pa:08x} = 0x{w:08x} ({bits} bits off 0xAAAAAAAA; "
                f"neighbors: prev={prev_b}, next={next_b})"
            )
            if 11 <= bits <= 13 and (prev_b is None or prev_b <= 10) and (next_b is None or next_b <= 10):
                out.append(
                    "  --> DIAGNOSIS: Isolated 11-13 bit DRAM decay word. "
                    "Fixed in cinema-update (MLV2.TAR 5fea6c2f+); old pack/APK uses 10-bit limit."
                )
            elif bits >= 14:
                out.append(
                    "  --> DIAGNOSIS: Word is >=14 bits off 0xAAAAAAAA (heavy decay or active RTOS data)."
                )
    return out


def build_report(out_dir: Path, results: dict[str, str]) -> str:
    lines = [
        "=== A7 III MODS Camera Diagnostic Report ===",
        f"Timestamp: {datetime.datetime.now().isoformat(timespec='seconds')}",
        f"Saved to:  {out_dir}",
        "",
        "--- Files fetched ---",
    ]
    for cam_path, status in results.items():
        lines.append(f"  {cam_path}: {status}")

    for name in ("receipt", "mod_loader.log", "face_120p.log", "film_sims_3d.log", "recipe_lab.log",
                 "cinema_hud.log", "pro_422_advanced.log", "pro_422_bitrate.log"):
        p = out_dir / name
        if not p.exists():
            continue
        content = p.read_text(encoding="utf-8", errors="replace").strip()
        lines.append("")
        lines.append(f"--- {name} ---")
        if name == "film_sims_3d.log":
            diag = analyze_fs3d_log(content)
            if diag:
                lines.append("[ERR 25 / Guard Summary]")
                lines.extend(diag)
                lines.append("")
        # Keep report compact if a log is huge
        log_lines = content.splitlines()
        if len(log_lines) > 120:
            lines.extend(log_lines[:40])
            lines.append(f"... ({len(log_lines) - 80} lines omitted; see {p.name}) ...")
            lines.extend(log_lines[-40:])
        else:
            lines.extend(log_lines)

    return "\n".join(lines) + "\n"


def _load_runner():
    spec = importlib.util.spec_from_file_location("a7m3_runner", RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {RUNNER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only A7 III RAM log fetcher & ERR 25 analyzer.")
    ap.add_argument("--analyze", type=Path, help="Offline: analyze an existing film_sims_3d.log file")
    ap.add_argument("--out-dir", type=Path, default=None, help="Output folder (default: camera_logs/diag_<time>)")
    args = ap.parse_args(argv)

    if args.analyze:
        txt = args.analyze.read_text(encoding="utf-8", errors="replace")
        diag = analyze_fs3d_log(txt)
        print("\n".join(diag) if diag else "No ERR 25 / guard errors found in log.")
        return 0

    runner = _load_runner()
    pmca_dir = REPO_ROOT
    if not (pmca_dir / "pmca").is_dir():
        pmca_dir = runner._default_pmca_dir()

    try:
        stack = runner.load_usb_stack(pmca_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: USB/PMCA stack unavailable: {exc}", file=sys.stderr)
        print("Run: .venv/bin/python -m pip install -r requirements.txt", file=sys.stderr)
        return 1

    pids = runner.scan_sony_pids(stack)
    print("USB 054C devices:", [f"054C:{p:04X}" for p in sorted(pids)] or "none")
    if not (set(pids) & {runner.PID_MASS_STORAGE, runner.PID_SERVICE}):
        print("FAIL: A7 III not detected in Mass Storage (054C:0C02) or Service mode (054C:0336).", file=sys.stderr)
        print("Checklist: camera ON (do NOT pull battery!), USB Connection = Mass Storage, SD card unmounted.", file=sys.stderr)
        return 2

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = args.out_dir or (REPO_ROOT / "camera_logs" / f"diag_{stamp}")
    events: list[dict] = []
    print(f"Fetching RAM logs (read-only) -> {out_dir}")
    results = runner.execute_fetch_logs(stack, events, out_dir)
    report = build_report(out_dir, results)
    report_path = out_dir / "report.txt"
    report_path.write_text(report, encoding="utf-8")

    print()
    print(report)
    print(f"Done! Share {report_path} (or paste the output above).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
