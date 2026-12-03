"""Flash ASG firmware without the BOOTSEL button (firmware >= 0.1.0 with 'bootloader' command).

Usage: python flash.py COM15 [path\\to\\asg.uf2]
COM15 = telemetry/management CDC. Only reboots the Pico; sends nothing to the drives.
"""
import json
import os
import shutil
import string
import sys
import time

import serial


def find_rpi_drive():
    for letter in string.ascii_uppercase:
        if os.path.exists(f"{letter}:\\INFO_UF2.TXT"):
            return f"{letter}:\\"
    return None


def main():
    port = sys.argv[1]
    uf2 = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(__file__), "..", "firmware", "build", "asg.uf2")
    with serial.Serial(port, 115200, timeout=1) as s:
        s.write((json.dumps({"v": 1, "id": 1, "cmd": "bootloader"}) + "\n").encode())
        time.sleep(0.3)
    drive = None
    for _ in range(40):
        drive = find_rpi_drive()
        if drive:
            break
        time.sleep(0.25)
    if not drive:
        sys.exit("BOOTSEL drive not found")
    shutil.copy(uf2, drive)
    print("flashed", uf2, "->", drive)


if __name__ == "__main__":
    main()
