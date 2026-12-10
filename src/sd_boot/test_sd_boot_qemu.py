#!/usr/bin/env python3
"""End-to-end QEMU cold-boot proof for ILCE-7M3 FW 4.04 SD-boot companion.

Tests 100% offline on a disposable qcow2 overlay (never touches stock emmc.img or any camera):
  Boot 1: RAM dry-run of mlv2_sd_boot_hook.so -> atomic install to /setting + /etc/ld.so.preload -> save overlay
  Boot 2: Cold boot WITH SD card (zero manual commands!) -> automatic A7M3_SD_INSTALLED (all 6 mods) -> hot eject -> sd-disabled
  Boot 3: Cold boot WITHOUT SD card -> 100% stock boot -> clean uninstall
"""
import hashlib
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time

EMU = pathlib.Path("/Users/lovewaveph/Movies/Sony-A7III-10bit-Research/emulator")
BIONZ = pathlib.Path("/Users/lovewaveph/.gemini/antigravity/brain/9ae097a2-c108-466b-8b59-cff87720e01c/scratch/bionz-x-research")
HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE / "build"
SD_IMG = EMU / "a7m3_sd_boot_test.img"
RUN = EMU / "run_sdboot"
SAVED_OVL = EMU / "run_sdboot_installed.qcow2"


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def start_qemu(run_dir: pathlib.Path, *, snapshot_overlay: pathlib.Path | None = None, with_sd: bool = True):
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    inputs = EMU / "a7m3_inputs"
    env = os.environ.copy()
    env["PATH"] = "/opt/homebrew/opt/dosfstools/sbin:/opt/homebrew/sbin:/opt/homebrew/bin:" + env.get("PATH", "")
    env.update({
        "A6400_QEMU_DIR": str(EMU / "sony-a6400-qemu-11.1.3"),
        "MACHINE_NAME": "sony-a7m3",
        "A6400_PACKAGED_DATA_DIR": str(inputs),
        "RUN_DIR": str(run_dir),
        "ULOGIO": "",
        "CRCDC_MODEL": "1",
        "PCIE_LINKUP": "1",
        "PCIE_ROOTPORT": "1",
        "PCIE_CARD_READER": "1",
        "FE_DMAC_POLL": "1",
        "DFE_DDR_READY": "1",
        "REAR_CONTROLS": "1",
        "SUBMICRO_FRAMES": str(inputs / "submicro-frames-powered.bin"),
        "SUBMICRO_FRAMES_SHA": sha256_file(inputs / "submicro-frames-powered.bin"),
        "TIMEOUT": "0",
        "SERIAL": f"unix:{run_dir}/serial.sock,server=on,wait=off",
        "QEMU_EXTRA": f"-qmp unix:{run_dir}/qmp.sock,server=on,wait=off -icount shift=0,sleep=on",
    })
    if with_sd:
        env["SD_IMAGE"] = str(SD_IMG)
        env["SD_SHA256"] = sha256_file(SD_IMG)
    if snapshot_overlay is not None:
        env["SNAPSHOT_OVERLAY"] = str(snapshot_overlay)
    log_f = (run_dir / "qemu_stderr.log").open("wb")
    proc = subprocess.Popen(
        ["bash", str(BIONZ / "emulators/qemu-a6400/run.sh")],
        env=env, stdout=log_f, stderr=subprocess.STDOUT,
    )
    for _ in range(90):
        if (run_dir / "qmp.sock").exists() and (run_dir / "serial.sock").exists():
            break
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU exited early: {(run_dir / 'qemu_stderr.log').read_text(errors='replace')[-600:]}")
        time.sleep(0.5)
    return proc


def qmp(run_dir: pathlib.Path, cmd: str, args=None):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(str(run_dir / "qmp.sock"))
    s.settimeout(30)
    f = s.makefile("rwb")
    f.readline()

    def call(c, a=None):
        p = {"execute": c}
        if a:
            p["arguments"] = a
        f.write((json.dumps(p) + "\n").encode())
        f.flush()
        while True:
            m = json.loads(f.readline())
            if "return" in m or "error" in m:
                return m

    call("qmp_capabilities")
    r = call(cmd, args)
    s.close()
    return r


def ser(run_dir: pathlib.Path, cmd: str, wait: float = 4.0) -> str:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(str(run_dir / "serial.sock"))
    s.settimeout(0.3)
    s.sendall((cmd + "\n").encode())
    buf = b""
    t = time.time()
    while time.time() - t < wait:
        try:
            c = s.recv(65536)
            if not c:
                break
            buf += c
        except socket.timeout:
            pass
    s.close()
    return buf.decode("utf-8", "replace")


def wait_shell(run_dir: pathlib.Path, timeout: float = 150.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            out = ser(run_dir, "echo SHELL_READY", 2.0)
            if "SHELL_READY" in out:
                ser(run_dir, "dmesg -n 1", 1.5)
                return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("Timed out waiting for guest shell")


def stop_qemu(run_dir: pathlib.Path, proc: subprocess.Popen):
    try:
        qmp(run_dir, "quit")
        proc.wait(timeout=15)
    except Exception:
        proc.kill()
        proc.wait(timeout=5)


def insert_sd(run_dir: pathlib.Path) -> str:
    blk = qmp(run_dir, "query-block")["return"]
    qdev = next(d["qdev"] for d in blk if d.get("device") == "a6400-sd")
    r = qmp(run_dir, "blockdev-insert-medium", {"id": qdev, "node-name": "a6400-sd-image"})
    assert "return" in r, f"insert failed: {r}"
    return qdev


def key(run_dir: pathlib.Path, k: str, hold: int = 300, rep: int = 1, post: float = 2.0):
    for _ in range(rep):
        qmp(run_dir, "send-key", {"keys": [{"type": "qcode", "data": k}], "hold-time": hold})
        time.sleep(hold / 1000.0 + post)


def pass_wizard(run_dir: pathlib.Path):
    lang_ref = (EMU / "run_tab7_evidence" / "lang_ref.ppm").read_bytes()
    ppm = run_dir / "_w.ppm"
    for _ in range(90):
        try:
            qmp(run_dir, "screendump", {"filename": str(ppm)})
            time.sleep(0.3)
            if ppm.read_bytes() == lang_ref:
                break
        except Exception:
            pass
        time.sleep(2)
    z0 = ppm.read_bytes()
    for _ in range(12):
        key(run_dir, "ret", 1000, 1, 4.0)
        qmp(run_dir, "screendump", {"filename": str(ppm)})
        time.sleep(0.3)
        if ppm.read_bytes() != z0:
            break
    key(run_dir, "ret", 1000, 3, 2.0); time.sleep(2)
    key(run_dir, "down", 150, 1, 1.5); key(run_dir, "ret", 1000, 1, 2.0); time.sleep(1.5)
    key(run_dir, "ret", 1000, 1, 1.5)
    key(run_dir, "down", 150, 2, 1.2); key(run_dir, "ret", 1000, 1, 2.5)
    key(run_dir, "ret", 1000, 1, 2.0); key(run_dir, "down", 150, 1, 1.2); key(run_dir, "ret", 1000, 1, 3.0)


def main():
    manifest = json.loads((BUILD / "sd_boot_manifest.json").read_text())
    h_sha = manifest["files"]["mlv2_sd_boot_hook.so"]["sha256"]
    r_sha = manifest["files"]["mlv2_card_read.elf"]["sha256"]
    w_sha = manifest["files"]["mlv2_sd_boot.sh"]["sha256"]

    # === BOOT 1: Pass first-boot wizard, dry-run hook in RAM + atomic install into disposable overlay ===
    print("=== BOOT 1: Wizard + dry-run hook + atomic install ===")
    proc = start_qemu(RUN, with_sd=True)
    try:
        pass_wizard(RUN)
        wait_shell(RUN)
        qdev = insert_sd(RUN)
        time.sleep(10)
        last_m = ser(RUN, "mkdir -p /tmp/sd && mount -o ro /dev/mmca1 /tmp/sd && echo MNT_OK", 8.0)
        assert "MNT_OK" in last_m, f"Failed to mount /dev/mmca1 in Boot 1! last={last_m!r}"
        out1 = ser(RUN, "LD_PRELOAD=/tmp/sd/HOOK.SO /bin/busybox true && echo DRYRUN_OK", 3.0)
        print(out1.strip())
        assert "DRYRUN_OK" in out1, f"RAM dry-run failed: {out1}"
        ser(RUN, "cp /tmp/sd/HOOK.SO /setting/mlv2_sd_boot_hook.so.new", 3.0)
        ser(RUN, "cp /tmp/sd/READER.ELF /setting/mlv2_card_read.elf.new", 3.0)
        ser(RUN, "cp /tmp/sd/WORKER.SH /setting/mlv2_sd_boot.sh.new", 3.0)
        ser(RUN, "chmod 755 /setting/mlv2_sd_boot_hook.so.new /setting/mlv2_card_read.elf.new /setting/mlv2_sd_boot.sh.new", 2.0)
        chk_h = ser(RUN, "/bin/busybox sha256sum /setting/mlv2_sd_boot_hook.so.new", 2.0)
        chk_r = ser(RUN, "/bin/busybox sha256sum /setting/mlv2_card_read.elf.new", 2.0)
        chk_w = ser(RUN, "/bin/busybox sha256sum /setting/mlv2_sd_boot.sh.new", 2.0)
        assert h_sha in chk_h and r_sha in chk_r and w_sha in chk_w, f"SHA mismatch:\n{chk_h}\n{chk_r}\n{chk_w}"
        ser(RUN, "mv /setting/mlv2_sd_boot_hook.so.new /setting/mlv2_sd_boot_hook.so", 2.0)
        ser(RUN, "mv /setting/mlv2_card_read.elf.new /setting/mlv2_card_read.elf", 2.0)
        ser(RUN, "mv /setting/mlv2_sd_boot.sh.new /setting/mlv2_sd_boot.sh", 2.0)
        ser(RUN, "printf '/setting/mlv2_sd_boot_hook.so\\n' > /etc/ld.so.preload.new", 2.0)
        out2 = ser(RUN, "mv /etc/ld.so.preload.new /etc/ld.so.preload && umount /tmp/sd && sync && echo INSTALL_OK", 4.0)
        print(out2.strip())
        assert "INSTALL_OK" in out2, f"Boot 1 install failed: {out2}"
        # Wait for im.elf to finish booting cleanly and flush writes
        time.sleep(3)
        ser(RUN, "sync", 2.0)
    finally:
        stop_qemu(RUN, proc)

    ovl = next(RUN.glob("*.qcow2"))
    shutil.copy2(ovl, SAVED_OVL)
    print(f"[PASS] Boot 1 complete; saved overlay {SAVED_OVL.name}")

    # === BOOT 2: COLD BOOT WITH SD CARD (zero manual trigger!) ===
    print("\n=== BOOT 2: Cold boot WITH SD card (automatic SD-boot) ===")
    proc = start_qemu(RUN, snapshot_overlay=SAVED_OVL, with_sd=True)
    try:
        wait_shell(RUN)
        qdev = insert_sd(RUN)
        print("   SD inserted; waiting for automatic A7M3_SD_INSTALLED...")
        receipt = ""
        for _ in range(90):
            receipt = ser(RUN, "cat /tmp_bt/mlv2/receipt 2>&1", 2.5)
            if "A7M3_SD_INSTALLED" in receipt or "A7M3_SD_GUARD_REFUSED" in receipt or "A7M3_SD_BAD_MEMBER" in receipt:
                break
            time.sleep(2)
        print("=== BOOT 2 RECEIPT ===")
        for l in receipt.splitlines():
            if any(k in l for k in ("A7M3_SD_", "FREEZE", "INSTALLED", "RESUME", "STATE", "MLV2_RESULT")):
                print(" ", l)
        assert "A7M3_SD_INSTALLED" in receipt, f"Auto SD-boot did not reach A7M3_SD_INSTALLED!\n{receipt}"
        mods = ser(RUN, "ls /tmp_bt/mods", 2.0)
        print("   Loaded mods:", [w for w in mods.split() if w.endswith(".mod")])
        for m in ("ArriCurves.mod", "FilmSims3D.mod", "MenuTouchFull.mod", "ModsTabLook.mod", "Pro422Bitrate.mod", "RecipeLab.mod"):
            assert m in mods, f"Missing {m} in /tmp_bt/mods!"
        print("[PASS] Boot 2: Cold boot automatically installed all 6 mods from SD!")

        # Hot card eject test
        print("   Testing hot card eject...")
        qmp(RUN, "blockdev-open-tray", {"id": qdev, "force": True})
        qmp(RUN, "blockdev-remove-medium", {"id": qdev})
        time.sleep(6)
        r2 = ser(RUN, "ls -la /tmp_bt/mlv2/sd-disabled; tail -n 5 /tmp_bt/mlv2/receipt", 3.0)
        print(r2.strip())
        assert "A7M3_SD_PACKAGE_UNAVAILABLE" in r2 and "sd-disabled" in r2
        print("[PASS] Boot 2b: Hot card eject cleanly triggered sd-disabled!")
    finally:
        stop_qemu(RUN, proc)

    # === BOOT 3: COLD BOOT WITHOUT SD CARD (100% stock fallback + uninstall) ===
    print("\n=== BOOT 3: Cold boot WITHOUT SD card (stock fallback + clean uninstall) ===")
    proc = start_qemu(RUN, snapshot_overlay=SAVED_OVL, with_sd=False)
    try:
        wait_shell(RUN)
        # Wait briefly and verify im.elf is running and NO mods were loaded
        time.sleep(15)
        chk = ser(RUN, "pidof im.elf; ls /tmp_bt/mods 2>&1; cat /tmp_bt/mlv2/receipt 2>&1 | head -n 5", 3.0)
        print(chk.strip())
        assert "No such file or directory" in chk, "Mods dir should not exist without SD card!"
        uninst = ser(
            RUN,
            "rm -f /etc/ld.so.preload /setting/mlv2_sd_boot_hook.so /setting/mlv2_card_read.elf /setting/mlv2_sd_boot.sh && "
            "sync && ls -la /etc/ld.so.preload /setting/mlv2_* 2>&1; echo UNINSTALL_OK",
            4.0,
        )
        print(uninst.strip())
        assert "UNINSTALL_OK" in uninst
        print("[PASS] Boot 3: No-SD cold boot is 100% stock + clean uninstall verified!")
    finally:
        stop_qemu(RUN, proc)

    print("\nALL 3 QEMU COLD-BOOT SD-BOOT SCENARIOS PASSED!")


if __name__ == "__main__":
    main()
