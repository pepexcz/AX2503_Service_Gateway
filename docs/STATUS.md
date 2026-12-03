# Status (honest)

## Verified on real hardware (earlier MicroPython session)
UART1 GP4/GP5 through MAX3232 at 9600 8N1; `\ 5`, `ADDR`, `VER`, `ACTIVE`, `READY`, `REMOTE`, `DRVSTAT`, `ERRCODE`,
`OPMODE`, `EN`, `J 1000`, `J 0`, `DIS` worked on drive 5; reply = echo + CRLF + data + CRLF + `-->`; BEL (0x07) precedes errors.

## Built, not run on hardware
C++ firmware (`asg.uf2`). Not flashed, USB enumeration, GPIO FSM and Command Manager untested on the device.

## Simulation only
Python tests use a model of drive and firmware; they are not hardware verification.

## Unverified / TODO
- `CLRFAULT` syntax for firmware 6.68 (assumed); `\ 6` / `\ 7` behavior (on one unit `\ 7` returned ERR).
- Placeholder USB VID/PID; udev rules and install.sh untested on Linux; PyVCP panel and real HAL API untested.
- Flash persistence of the registry; adaptive telemetry; Studio tabs Parameter Editor, Scope, Configuration, Diagnostics;
  exclusive service transfer modes (XMODEM etc.); WSL2 tests of shell scripts.
- Official Beckhoff/Kollmorgen command reference not obtained.
