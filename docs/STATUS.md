# Status (honest)

## Verified on real hardware (earlier MicroPython session)
UART1 GP4/GP5 through MAX3232 at 9600 8N1; `\ 5`, `ADDR`, `VER`, `ACTIVE`, `READY`, `REMOTE`, `DRVSTAT`, `ERRCODE`,
`OPMODE`, `EN`, `J 1000`, `J 0`, `DIS` worked on drive 5; reply = echo + CRLF + data + CRLF + `-->`; BEL (0x07) precedes errors.

## Verified on real hardware (C++ firmware 0.1.0, 2026-12-03)
Flashed to RP2040; dual USB CDC enumerates (CDC0 ASCII service = COM16, CDC1 telemetry = COM15); NDJSON hello/status work;
read-only RS232 transactions via CDC0 on drive 5 (ADDR, VER, ACTIVE, READY, REMOTE, DRVSTAT, ERRCODE) succeed, 0 timeouts;
background polling and telemetry events run. Flashing without BOOTSEL via `tools\flash.py` (`bootloader` command on CDC1) works.
No EN/DIS/CLRFAULT was sent by the C++ firmware in this session.

## Built, not verified on hardware
GPIO FSM (GP2 enable, GP3 reset; internal pull-downs enabled so unconnected inputs mean "no enable"): nothing is wired to GP2/GP3,
so EN/DIS/RESET via GPIO untested. Drives 6 and 7 not connected/tested through the firmware. Exclusive mode untested on device.
## Simulation only
Python tests use a model of drive and firmware; they are not hardware verification.

## Unverified / TODO
- `CLRFAULT` syntax for firmware 6.68 (assumed); `\ 6` / `\ 7` behavior (on one unit `\ 7` returned ERR).
- Placeholder USB VID/PID; udev rules and install.sh untested on Linux; PyVCP panel and real HAL API untested.
- Flash persistence of the registry; adaptive telemetry; Studio tabs Parameter Editor, Scope, Configuration, Diagnostics;
  exclusive service transfer modes (XMODEM etc.); WSL2 tests of shell scripts.
- Official Beckhoff/Kollmorgen command reference not obtained.
