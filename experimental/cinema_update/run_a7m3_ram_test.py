"""Fail-safe USB-to-RAM host runner for the ILCE-7M3 (a7 III) FW 4.04 Mod Loader v2 test (v3).

Upstream: forked from ivica00 / AlphaPrism-dev/prism-research (tools/research/run_a7m3_ram_test.py), MIT License.
See LICENSES/MIT-prism-research-ivica00.txt.

Stages MLV2.TAR directly over USB into /tmp_bt/mlv2/ (RAM tmpfs) — no SD card needed:
  1. Verifies MLV2.TAR and libJit.so SHA-256 digests before touching USB.
  2. Checks USB PID (accepts only 054C:0C02 Mass Storage or 054C:0336 service mode).
  3. Enters service mode, authenticates, mounts /tmp/jiritsu, uploads libJit.so,
     immediately deletes libJit.so, waits 1.5s for /tmp_bt tmpfs, uploads MLV2.TAR
     in 20 KiB chunks to /tmp_bt/mlv2/p000..p035 + usb_ready, reads back the
     /tmp_bt/mlv2/receipt, unmounts, and exits service mode in a guaranteed cleanup block.

Default mode is --check (read-only preflight). Pass --run to execute on a camera.
--fetch-logs (read-only) copies the camera's /tmp_bt mod logs + receipt back to camera_logs/<time>/.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import struct
import sys
import time

PINNED_FILES = {
    "MLV2.TAR": (
        296960,
        "c9dd80f09f233771001836853f17599b2ddcb67ab868d62f5a3e9d29b0d64d7d",
    ),
    "libJit.so": (
        17116,
        "34e2c16bcc884bb34017650f3725c747248217b86b80bb01797853c5b51a81a8",
    ),
}

SONY_VID = 0x054C
PID_AUTO = 0x0C01
PID_MASS_STORAGE = 0x0C02
PID_SERVICE = 0x0336

JIRITSU_CATEGORY = 0x1001
JIRITSU_MOUNT = 0x4002
JIRITSU_SET_FILE_PATH = 0x400F
JIRITSU_SET_FILE2 = 0x4010
JIRITSU_GET_FILE2 = 0x4011
JIRITSU_FILE_DELETE2 = 0x4012

LIBJIT_TARGET = "/tmp/jiritsu/libJit.so"
USB_CHUNK_BYTES = 20480
RAM_STAGE_PREFIX = "/tmp/jiritsu/../../tmp_bt/mlv2"


class JiritsuStatus(RuntimeError):
    def __init__(self, code: int, status: int):
        self.code = code
        self.status = status
        super().__init__(f"Jiritsu command {code:#06x} failed with status {status:#010x}")


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _default_bundle_dir() -> Path:
    here = Path(__file__).resolve().parent
    if (here / "MLV2.TAR").is_file() and (here / "libJit.so").is_file():
        return here
    return here.parents[1] / "artifacts" / "tests" / "a7m3-senser-ramkit-test-v3" / "a7m3-fw404-ram-test-pack-v3"


def _default_pmca_dir() -> Path | None:
    here = Path(__file__).resolve().parent
    for base in (here, here.parent, here.parents[1]):
        cand = base / "research" / "zve10"
        if (cand / "pmca").is_dir():
            return cand
        if (base / "pmca").is_dir():
            return base
    return None


def verify_bundle(bundle_dir: Path) -> dict[str, dict[str, object]]:
    """Verify MLV2.TAR and libJit.so exist and match pinned (or manifest) digests."""
    expected = dict(PINNED_FILES)
    manifest_path = bundle_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for name in ("MLV2.TAR", "libJit.so"):
            if name in manifest.get("files", {}):
                entry = manifest["files"][name]
                exp_bytes, exp_sha = expected[name]
                if entry["bytes"] != exp_bytes or entry["sha256"] != exp_sha:
                    raise ValueError(
                        f"manifest.json mismatch for {name}: "
                        f"expected ({exp_bytes}, {exp_sha}), got ({entry['bytes']}, {entry['sha256']})"
                    )
    results: dict[str, dict[str, object]] = {}
    for name, (exp_bytes, exp_sha) in expected.items():
        path = bundle_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"Missing required bundle file: {path}")
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if len(data) != exp_bytes or sha != exp_sha:
            raise ValueError(
                f"{name} digest mismatch: expected ({exp_bytes} B, {exp_sha}), "
                f"got ({len(data)} B, {sha})"
            )
        results[name] = {"path": str(path), "bytes": len(data), "sha256": sha}
    return results


def load_usb_stack(pmca_dir: Path | None):
    """Import pyusb/libusb and Sony-PMCA-RE lazily."""
    if pmca_dir is not None and str(pmca_dir) not in sys.path:
        sys.path.insert(0, str(pmca_dir))
    import libusb_package  # noqa: PLC0415
    import usb.backend.libusb1 as libusb1  # noqa: PLC0415
    import usb.core  # noqa: PLC0415
    import usb.util  # noqa: PLC0415
    from pmca.usb.driver.generic import GenericUsbDriver  # noqa: PLC0415
    from pmca.usb.driver.generic.libusb import UsbBackend  # noqa: PLC0415
    from pmca.usb.sony import SonySenserAuthDevice, SonySenserDevice  # noqa: PLC0415

    backend = libusb1.get_backend(find_library=libusb_package.find_library)
    return {
        "usb_core": usb.core,
        "usb_util": usb.util,
        "backend": backend,
        "GenericUsbDriver": GenericUsbDriver,
        "UsbBackend": UsbBackend,
        "SonySenserAuthDevice": SonySenserAuthDevice,
        "SonySenserDevice": SonySenserDevice,
    }


def scan_sony_pids(stack) -> dict[int, object]:
    devices = stack["usb_core"].find(find_all=True, idVendor=SONY_VID, backend=stack["backend"])
    return {d.idProduct: d for d in devices}


def validate_camera_pids(pids: dict[int, object]) -> int:
    """Ensure only ILCE-7M3 Mass Storage (0C02) or service mode (0336) is selected."""
    if PID_SERVICE in pids:
        return PID_SERVICE
    if PID_MASS_STORAGE in pids:
        return PID_MASS_STORAGE
    if PID_AUTO in pids:
        raise RuntimeError(
            "Camera is in USB Auto mode (054C:0C01). "
            "Set Setup -> USB Connection -> Mass Storage and reconnect."
        )
    if pids:
        found = ", ".join(f"054C:{p:04X}" for p in sorted(pids))
        raise RuntimeError(f"Unsupported Sony camera PID {found} (expected ILCE-7M3 054C:0C02).")
    raise RuntimeError("No Sony camera (054C:0C02) detected over USB.")


def jiritsu_cmd(senser_dev, code: int, body: bytes, events: list[dict], *, log_event: bool = True) -> bytes:
    if code not in (
        JIRITSU_MOUNT,
        JIRITSU_SET_FILE_PATH,
        JIRITSU_SET_FILE2,
        JIRITSU_GET_FILE2,
        JIRITSU_FILE_DELETE2,
    ):
        raise ValueError(f"Disallowed Jiritsu command {code:#06x}")
    pkt = struct.pack("<HH", JIRITSU_CATEGORY, code) + body
    res, data = senser_dev.sendSenserPacket(0x40, pkt)
    data = bytes(data)
    if res != 0 or len(data) < 4:
        raise RuntimeError(f"Senser envelope error for {code:#06x}: res={res!r} len={len(data)}")
    status = struct.unpack_from("<I", data)[0]
    if log_event:
        events.append({"t": _utc_now(), "code": f"{code:#06x}", "req_bytes": len(body), "status": f"{status:#010x}"})
    if status != 0:
        raise JiritsuStatus(code, status)
    return data[4:]


def _claim_interface0(stack, device, events: list[dict]) -> None:
    try:
        if hasattr(device, "is_kernel_driver_active") and device.is_kernel_driver_active(0):
            device.detach_kernel_driver(0)
            events.append({"t": _utc_now(), "event": "kernel_driver_detached"})
    except Exception as exc:  # noqa: BLE001 - not supported on all backends/OSes
        events.append({"t": _utc_now(), "event": f"detach_kernel_driver: {exc!r}"})
    try:
        device.set_configuration()
    except Exception as exc:  # noqa: BLE001 - recorded, non-fatal if already configured
        events.append({"t": _utc_now(), "event": f"set_configuration: {exc!r}"})
    stack["usb_util"].claim_interface(device, 0)


def _upload_file(senser, remote_path: str, payload: bytes, events: list[dict], *, log_event: bool = True) -> None:
    path_payload = b"\x00" + remote_path.encode("ascii") + b"\x00"
    jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, path_payload, events, log_event=log_event)
    jiritsu_cmd(senser, JIRITSU_SET_FILE2, b"\x00\xff\x00" + payload, events, log_event=log_event)


def enter_service_mode(stack, events: list[dict], *, poll_sleep: float = 0.5):
    """Mass Storage (0C02) -> authenticated service mode (0336). Returns (svc_dev, svc_auth, senser).
    The caller must stop svc_auth and dispose svc_dev (see _leave_service_mode)."""
    pids = scan_sony_pids(stack)
    pid = validate_camera_pids(pids)
    events.append({"t": _utc_now(), "event": "usb_detected", "pids": [f"{p:04X}" for p in sorted(pids)]})

    if pid == PID_MASS_STORAGE:
        ms_dev = pids[PID_MASS_STORAGE]
        _claim_interface0(stack, ms_dev, events)
        ms_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](ms_dev)))
        ms_auth.start()
        ms_auth.authenticate()
        ms_auth.stop()
        stack["usb_util"].dispose_resources(ms_dev)
        events.append({"t": _utc_now(), "event": "entry_auth_ok"})
        for _ in range(60):
            time.sleep(poll_sleep)
            if PID_SERVICE in scan_sony_pids(stack):
                break
        else:
            raise RuntimeError("Camera did not re-enumerate as service mode 054C:0336.")
        if poll_sleep > 0:
            time.sleep(min(2.0, poll_sleep * 4))

    svc_pids = scan_sony_pids(stack)
    if PID_SERVICE not in svc_pids:
        raise RuntimeError("054C:0336 service device not found.")
    svc_dev = svc_pids[PID_SERVICE]
    _claim_interface0(stack, svc_dev, events)
    svc_auth = stack["SonySenserAuthDevice"](stack["GenericUsbDriver"](stack["UsbBackend"](svc_dev)))
    svc_auth.start()
    svc_auth.authenticate()
    events.append({"t": _utc_now(), "event": "service_auth_ok"})
    senser = stack["SonySenserDevice"](svc_auth.driver)
    return svc_dev, svc_auth, senser


def _leave_service_mode(stack, svc_dev, svc_auth, events: list[dict]) -> None:
    try:
        svc_auth.stop()
        events.append({"t": _utc_now(), "event": "service_stop_ok"})
    finally:
        stack["usb_util"].dispose_resources(svc_dev)


def execute_ram_launch(
    stack,
    libjit_bytes: bytes,
    tar_bytes: bytes,
    events: list[dict],
    *,
    poll_sleep: float = 0.5,
) -> str | None:
    """Run the v3 USB-to-RAM Jiritsu sequence with guaranteed cleanup."""
    svc_dev, svc_auth, senser = enter_service_mode(stack, events, poll_sleep=poll_sleep)

    mounted = False
    uploaded_lib = False
    receipt_text: str | None = None
    try:
        jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x00", events)
        mounted = True
        uploaded_lib = True
        _upload_file(senser, LIBJIT_TARGET, libjit_bytes, events)
        events.append({"t": _utc_now(), "event": "libjit_set_file2_ok"})

        jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + LIBJIT_TARGET.encode("ascii") + b"\x00", events)
        jiritsu_cmd(senser, JIRITSU_FILE_DELETE2, b"\x00", events)
        uploaded_lib = False
        events.append({"t": _utc_now(), "event": "libjit_deleted"})

        if poll_sleep > 0:
            time.sleep(min(1.5, poll_sleep * 3))

        total_chunks = (len(tar_bytes) + USB_CHUNK_BYTES - 1) // USB_CHUNK_BYTES
        for idx in range(total_chunks):
            chunk = tar_bytes[idx * USB_CHUNK_BYTES : (idx + 1) * USB_CHUNK_BYTES]
            chunk_path = f"{RAM_STAGE_PREFIX}/p{idx:03d}"
            _upload_file(senser, chunk_path, chunk, events, log_event=False)
            if poll_sleep > 0:
                print(f"\rUploading MLV2.TAR to RAM: {idx + 1}/{total_chunks}", end="", flush=True)
        if poll_sleep > 0:
            print()
        events.append({"t": _utc_now(), "event": "tar_chunks_uploaded", "chunks": total_chunks, "bytes": len(tar_bytes)})

        _upload_file(senser, f"{RAM_STAGE_PREFIX}/usb_ready", b"ok\n", events)
        events.append({"t": _utc_now(), "event": "usb_ready_sent"})

        if poll_sleep > 0:
            time.sleep(3.0)

        try:
            jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + f"{RAM_STAGE_PREFIX}/receipt".encode("ascii") + b"\x00", events)
            raw = jiritsu_cmd(senser, JIRITSU_GET_FILE2, b"\x00", events)
            receipt_text = raw.decode("utf-8", errors="replace")
            events.append({"t": _utc_now(), "event": "receipt_read_ok", "receipt": receipt_text})
        except Exception as exc:  # noqa: BLE001 - non-fatal if camera already finished or busy
            events.append({"t": _utc_now(), "event": f"receipt_read_skipped: {exc!r}"})
    finally:
        if uploaded_lib:
            try:
                jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + LIBJIT_TARGET.encode("ascii") + b"\x00", events)
                jiritsu_cmd(senser, JIRITSU_FILE_DELETE2, b"\x00", events)
                events.append({"t": _utc_now(), "event": "libjit_deleted"})
            except Exception as exc:  # noqa: BLE001
                events.append({"t": _utc_now(), "event": f"cleanup_delete_error: {exc!r}"})
        if mounted:
            try:
                jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x01", events)
                events.append({"t": _utc_now(), "event": "unmounted"})
            except Exception as exc:  # noqa: BLE001
                events.append({"t": _utc_now(), "event": f"cleanup_umount_error: {exc!r}"})
        _leave_service_mode(stack, svc_dev, svc_auth, events)
    return receipt_text


# Camera-side logs that --fetch-logs reads (all in RAM tmpfs; read-only, nothing is written or deleted).
FETCH_LOG_PATHS = (
    "/tmp_bt/mlv2/receipt",
    "/tmp_bt/mods/mod_loader.log",
    "/tmp_bt/mods/film_sims_3d.log",
    "/tmp_bt/mods/recipe_lab.log",
    "/tmp_bt/mods/arrivederci.log",
    "/tmp_bt/mods/menu_touch_full.log",
    "/tmp_bt/mods/pro_422_bitrate.log",
    "/tmp_bt/mods/nr_film_grain.log",
    "/tmp_bt/mods/nr_full_bypass.log",
    "/tmp_bt/mods/nr_medium.log",
    "/tmp_bt/mods/nr_strong.log",
    "/tmp_bt/mods/no_tv_nag.log",
    "/tmp_bt/mods/sixk_2430.log",
    "/tmp_bt/mods/cinema_hud.log",
    "/tmp_bt/mods/pro_422_advanced.log",
    "/tmp_bt/mods/face_120p.log",
)
# GET_FILE2 joins SET_FILE_PATH to the Jiritsu area base (/tmp/jiritsu) without a `..` filter; bionz E0811
# read /tmp_bt on 4.04 with the relative form `../../tmp_bt/<name>`. The absolute form is the fallback.
FETCH_VIAS = ("../..", "/tmp/jiritsu/../..")
# GET_FILE2 reads 3 selector bytes (E0525/E0808): area 0 = /tmp/jiritsu, 0xFF = DMM, transform 0 (as SET_FILE2).
# A 1-byte body is rejected with the parameter error 0x10000201.
GET_FILE2_ARGS = b"\x00\xff\x00"


def execute_fetch_logs(stack, events: list[dict], out_dir: Path, *, poll_sleep: float = 0.5) -> dict[str, str]:
    """Read-only: service mode, mount, then SET_FILE_PATH + GET_FILE2 per log. Uploads, deletes or runs nothing.
    Returns {camera_path: "ok N B" | "missing/err ..."}; files are saved under out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    svc_dev, svc_auth, senser = enter_service_mode(stack, events, poll_sleep=poll_sleep)
    mounted = False
    try:
        jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x00", events)
        mounted = True
        for cam_path in FETCH_LOG_PATHS:
            errors = []
            for via in FETCH_VIAS:
                try:
                    jiritsu_cmd(senser, JIRITSU_SET_FILE_PATH, b"\x00" + (via + cam_path).encode("ascii") + b"\x00", events)
                    data = jiritsu_cmd(senser, JIRITSU_GET_FILE2, GET_FILE2_ARGS, events)
                except JiritsuStatus as exc:
                    errors.append(f"{via}: {exc.status:#010x}" if hasattr(exc, "status") else f"{via}: {exc}")
                    continue
                (out_dir / cam_path.rsplit("/", 1)[1]).write_bytes(data)
                results[cam_path] = f"ok {len(data)} B via {via}"
                break
            else:
                results[cam_path] = "not read (" + "; ".join(errors) + ")"
            events.append({"t": _utc_now(), "event": "fetch", "path": cam_path, "result": results[cam_path]})
    finally:
        if mounted:
            try:
                jiritsu_cmd(senser, JIRITSU_MOUNT, b"\x00\x01", events)
                events.append({"t": _utc_now(), "event": "unmounted"})
            except Exception as exc:  # noqa: BLE001
                events.append({"t": _utc_now(), "event": f"cleanup_umount_error: {exc!r}"})
        _leave_service_mode(stack, svc_dev, svc_auth, events)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--bundle-dir", type=Path, default=_default_bundle_dir())
    parser.add_argument("--pmca-dir", type=Path, default=_default_pmca_dir())
    parser.add_argument("--check", action="store_true", help="Verify hashes and USB readiness only (default)")
    parser.add_argument("--run", action="store_true", help="Execute the USB-to-RAM test on a connected ILCE-7M3")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation for --run")
    parser.add_argument("--fetch-logs", action="store_true",
                        help="Read-only: copy the camera's /tmp_bt mod logs and receipt to camera_logs/<time>/")
    args = parser.parse_args(argv)

    try:
        verified = verify_bundle(args.bundle_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL bundle verification: {exc}", file=sys.stderr)
        return 1

    print("Bundle OK:")
    for name, info in verified.items():
        print(f"  {name}: {info['bytes']} B  sha256={info['sha256']}")

    try:
        stack = load_usb_stack(args.pmca_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL USB/PMCA stack unavailable: {exc}", file=sys.stderr)
        print("Install pyusb + libusb-package (or run with repo research/zve10 on PYTHONPATH).", file=sys.stderr)
        return 1

    pids = scan_sony_pids(stack)
    print("USB 054C devices:", [f"054C:{p:04X}" for p in sorted(pids)] or "none")

    if args.fetch_logs:
        if args.run:
            print("Use --run or --fetch-logs, not both.", file=sys.stderr)
            return 2
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = args.bundle_dir / "camera_logs" / stamp
        events: list[dict] = []
        exit_code = 0
        try:
            results = execute_fetch_logs(stack, events, out_dir)
            for cam_path, res in results.items():
                print(f"  {cam_path}: {res}")
            print(f"Logs saved in: {out_dir}")
            print("The camera left service mode. Unplug USB; the mods keep running until power-off.")
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR: {exc}", file=sys.stderr)
            exit_code = 1
        finally:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "fetch_log.json").write_text(
                json.dumps({"events": events, "exit_code": exit_code}, indent=2) + "\n", encoding="utf-8")
        return exit_code

    if not args.run:
        try:
            pid = validate_camera_pids(pids)
            print(f"PREFLIGHT READY: detected 054C:{pid:04X}")
        except RuntimeError as exc:
            print(f"PREFLIGHT NOTE: {exc}")
        return 0

    if not args.yes:
        reply = input("Type YES to run USB-to-RAM test on ILCE-7M3 FW 4.04: ").strip()
        if reply != "YES":
            print("Aborted by user.")
            return 2

    events: list[dict] = []
    libjit_bytes = Path(verified["libJit.so"]["path"]).read_bytes()
    tar_bytes = Path(verified["MLV2.TAR"]["path"]).read_bytes()
    exit_code = 0
    receipt_text: str | None = None
    try:
        receipt_text = execute_ram_launch(stack, libjit_bytes, tar_bytes, events)
        if receipt_text:
            print("--- Camera receipt ---")
            print(receipt_text.rstrip())
            print("----------------------")
        print("SUCCESS: MLV2.TAR staged to RAM and camera exited service mode.")
        print("Unplug USB, press MENU -> check Tab 7 (Mods). Pull battery anytime to return 100% to stock.")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        log_path = args.bundle_dir / "a7m3_ram_test_log.json"
        log_path.write_text(
            json.dumps({"bundle": verified, "events": events, "exit_code": exit_code}, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Receipt log: {log_path}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
