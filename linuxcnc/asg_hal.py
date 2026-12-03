#!/usr/bin/env python3
"""LinuxCNC user-space component: ``loadusr -W asg_hal --mgmt /dev/asg-telemetry``.

Diagnostics only. Not part of the motion enable chain, amp-fault-in or E-STOP.
"""
import argparse
import sys
import time

import hal  # provided by LinuxCNC

try:
    from asg.hal_bridge import HalBridge
    from asg.mgmt_client import MgmtClient
except ImportError:
    sys.path.insert(0, "/usr/share/asg/python")
    from asg.hal_bridge import HalBridge
    from asg.mgmt_client import MgmtClient

import serial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mgmt", default="/dev/asg-telemetry")
    ap.add_argument("--name", default="asg")
    ap.add_argument("--period", type=float, default=0.5)
    a = ap.parse_args()
    port = None
    bridge = None
    try:
        while True:
            if port is None:
                try:
                    port = serial.Serial(a.mgmt, 115200, timeout=0.05)
                    client = MgmtClient(port, timeout=1.0)
                    if bridge is None:
                        bridge = HalBridge(hal, client, a.name)
                    else:
                        bridge.mgmt = client
                except (serial.SerialException, OSError):
                    port = None
                    if bridge is None:
                        time.sleep(1.0)
                        continue
                    bridge._mark_invalid()
            if bridge is not None:
                try:
                    bridge.update()
                except (serial.SerialException, OSError):
                    port = None
                    bridge._mark_invalid()
            time.sleep(a.period)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
