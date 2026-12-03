#!/bin/sh
# Installs the ASG LinuxCNC integration on the target machine (Debian/LinuxCNC 2.9).
# Does not modify any existing LinuxCNC configuration; prints the lines to add.
set -e
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX=/usr/share/asg
apt-get install -y python3-serial python3-pyqt6 2>/dev/null || echo "warning: install python3-serial and python3-pyqt6 manually"
mkdir -p "$PREFIX/python" "$PREFIX/linuxcnc"
cp -r "$HERE/python/asg" "$PREFIX/python/"
cp "$HERE/linuxcnc/asg_hal.py" "$HERE/linuxcnc/asg.hal" "$HERE/linuxcnc/asg_panel.xml" "$PREFIX/linuxcnc/"
cp "$HERE/linuxcnc/99-asg.rules" /etc/udev/rules.d/99-asg.rules
udevadm control --reload-rules && udevadm trigger
echo "Installed. Add to your HAL file:  source $PREFIX/linuxcnc/asg.hal"
echo "Service app: PYTHONPATH=$PREFIX/python python3 -m asg.studio --service /dev/asg-service --mgmt /dev/asg-telemetry"
