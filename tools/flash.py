"""Flash ASG firmware without the BOOTSEL button (firmware with the 'bootloader' command).

Usage: python flash.py PORT [path/to/asg.uf2]
PORT = telemetry/management CDC (Windows: COM15, Linux: /dev/ttyACM1). Only reboots the Pico; sends nothing to the drives.
Works on Windows, Linux and macOS.
"""
import getpass
import glob
import json
import os
import shutil
import string
import subprocess
import sys
import time

import serial

LABEL = "RPI-RP2"


def _linux_candidates():
    user = getpass.getuser()
    return [f"/media/{user}/{LABEL}", f"/run/media/{user}/{LABEL}", f"/media/{LABEL}", f"/mnt/{LABEL}"]


def _try_automount():
    dev = f"/dev/disk/by-label/{LABEL}"
    if os.path.exists(dev) and shutil.which("udisksctl"):
        subprocess.run(["udisksctl", "mount", "-b", dev], capture_output=True, check=False)


def find_rpi_drive():
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            if os.path.exists(f"{letter}:\\INFO_UF2.TXT"):
                return f"{letter}:\\"
        return None
    if sys.platform == "darwin":
        paths = [f"/Volumes/{LABEL}"]
    else:
        paths = _linux_candidates()
        if not any(os.path.exists(os.path.join(p, "INFO_UF2.TXT")) for p in paths):
            _try_automount()
        paths += glob.glob(f"/media/*/{LABEL}") + glob.glob(f"/run/media/*/{LABEL}")
    for p in paths:
        if os.path.exists(os.path.join(p, "INFO_UF2.TXT")):
            return p
    return None


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    port = sys.argv[1]
    uf2 = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "build", "asg.uf2")
    with serial.Serial(port, 115200, timeout=1) as s:
        s.write((json.dumps({"v": 1, "id": 1, "cmd": "bootloader"}) + "\n").encode())
        s.flush()
        time.sleep(0.3)
    drive = None
    for _ in range(60):
        drive = find_rpi_drive()
        if drive:
            break
        time.sleep(0.5)
    if not drive:
        sys.exit(f"{LABEL} drive not found (on Linux mount it manually or install udisks2)")
    shutil.copy(uf2, os.path.join(drive, "asg.uf2"))
    print("flashed", uf2, "->", drive)


if __name__ == "__main__":
    main()
