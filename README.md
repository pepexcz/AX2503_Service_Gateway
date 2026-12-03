# ASG - AX2503 Service Gateway

Autonomous RS232 service gateway for Beckhoff AX2503 drives based on Raspberry Pi Pico (RP2040).
LinuxCNC + Mesa 7i96S keep controlling motion via Step/Dir; the Pico is never in the motion path.

## Layout
- `firmware/` - C/C++ firmware (Pico SDK 2.x, TinyUSB, dual CDC). Build: `firmware\build.ps1` -> `firmware\build\asg.uf2`.
- `python/asg/` - Python API (`AsciiClient`, `MgmtClient`), simulator, HAL bridge, PyQt6 Service Studio.
- `python/tests/` - automated tests (simulation only).
- `linuxcnc/` - HAL component, HAL snippet, PyVCP panel, udev rules.
- `installer/` - `install.sh` (target machine), `tools/make_dist.py` builds the distribution zip.
- `backup/micropython_pico_v1/` - earlier working MicroPython test firmware (UART1 GP4/GP5, 9600 8N1).
- `docs/` - ARCHITECTURE, REQUIREMENTS, IMPLEMENTATION_PLAN, TEST_PLAN, STATUS.

## Windows quick start
```
C:\Espressif\tools\python\python.exe -m pip install pyserial PyQt6 pytest
cd python ; python -m pytest -q tests
python -m asg.studio --sim
firmware\build.ps1
```
Flash: hold BOOTSEL, plug in the Pico, copy `firmware\build\asg.uf2` to the `RPI-RP2` drive.

## Verified vs unverified
See `docs/STATUS.md`. Simulated tests are NOT hardware verification.
