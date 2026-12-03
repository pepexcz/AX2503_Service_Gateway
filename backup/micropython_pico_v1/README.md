# AX2503 Serial Controller - Windows / Thonny

MicroPython UART test application for a Raspberry Pi Pico connected to the
RS232 port of an AX2503 master. Startup sends no command, scanning never sends
`EN`, and an `EN` sent through the application requires explicit confirmation.

## Important protocol/documentation limitation

The command names and address-select form implemented here (`SCAN`, `VER`,
`ACTIVE`, `READY`, `REMOTE`, `DRVSTAT`, `ERRCODE`, `EN`, `DIS`, and `\ 7`)
are the forms requested for this project. I could not verify them against a
reliably accessible official Beckhoff AX2000/AX2500 ASCII Command Reference
during preparation. In particular, response terminators, address selection,
`SCAN` behavior, and the meaning/value encoding of state replies must be
checked against the reference for the exact AX2503 firmware before using the
application with a drive. In particular, verify that `SCAN` is a read-only
query before choosing the scan menu item. The software therefore reports raw
replies and timeouts and does not infer "drive enabled" from the mere
transmission of `EN`.

Do not treat this application or RS232 as a safety function.

## Hardware and wiring

Pico UART0 is configured for **9600 baud, 8 data bits, no parity, 1 stop bit,
no hardware flow control**:

| Raspberry Pi Pico | MAX3232 signal |
| --- | --- |
| GP4 / UART1 TX | T1IN (TTL input to the MAX3232) |
| GP5 / UART1 RX | R1OUT (TTL output from the MAX3232) |

Note: GP0/GP1 (UART0) did not work through the MAX3232 on the tested board, so UART1 on GP4/GP5 is used.
| 3V3(OUT) | VCC (3.3 V-compatible MAX3232 board) |
| GND | GND |

RS232 side to AX2503 Master X8:

| MAX3232 signal | AX2503 X8 |
| --- | --- |
| T1OUT (RS232 output) | Pin 2 / RxD |
| R1IN (RS232 input) | Pin 3 / TxD |
| GND | Pin 5 / AGND |

**Check the exact MAX3232 board before wiring.** `T1IN` is an input to the IC
and `R1OUT` is an output from the IC; inexpensive breakout boards may label
connectors as TX/RX from either the Pico or RS232 point of view. Identify the
board schematic/chip pin connections or verify continuity with power removed.
Do not connect based only on ambiguous TX/RX silkscreen. Ensure the board really
uses a 3.3 V supply and is not a 5 V-only MAX232 module.

Use the AX2503 documentation to confirm X8 pin numbering and signal ground.
Do not connect the Pico directly to the drive's RS232 pins.

## Files and installation

- `ax2503.py` - bounded UART I/O, command helpers, state reads, and safety gate.
- `main.py` - interactive Thonny menu.
- `test_simulated.py` - CPython tests using a fake UART (no hardware needed).

1. Install Thonny for Windows and connect the Pico by USB.
2. Select the Pico interpreter in **Tools > Options > Interpreter** and install
   MicroPython firmware if needed.
3. Before connecting to any drive, connect Pico GP0 to GP1 (common GND remains
   connected), leave the MAX3232/AX2503 disconnected, and upload `ax2503.py`
   and `main.py` to the Pico with those exact filenames.
4. Open `main.py` in Thonny and press **Run**. Choose **1 - UART loopback test**.
   The console should show `[LOOPBACK] PASS`. If it fails, stop and check the
   selected interpreter, GP0/GP1 wiring, and board power.
5. Stop the program, remove the GP0-GP1 jumper, power down, and wire the
   MAX3232 to X8 using the verified signal directions above.
6. With HW Enable inactive and the motor mechanically secured, restart
   `main.py`. After checking the commands against the exact drive manual, first
   choose **3/4 - Read status** or **2 - Scan** (only if `SCAN` is confirmed to
   be read-only). A missing
   response to `\ address` is expected by this application because address
   selection is treated as a no-reply operation; a timeout on the following
   query is reported separately and is not proof by itself that the address
   selection failed.
7. Use **5 - Send a manual ASCII command** for individual read queries. The
   application appends CR. It blocks a manual `EN`; use the dedicated enable
   menu only after the same axis has answered a valid read-only query and after
   verifying the drive reference and safety conditions. `ENABLE_ALL` additionally
   requires a successful read-only reply from all three configured addresses.

Run the simulator on Windows with Python:

```powershell
python -m unittest -v test_simulated.py
```

The simulator validates framing, echo filtering, timeout/error reporting,
silent address selection, and the enable safety gate. Its replies are invented
test data, not captures from real AX2503 hardware.

## Console commands and response handling

All commands are sent as ASCII followed by **CR**. Response collection is
time-bounded; CR/LF are accepted as line separators, exact command echo is
logged and ignored as a reply, and partial unterminated lines are marked
`[INCOMPLETE]`. No response before timeout is reported as `[TIMEOUT]`.

| Command | Use in this project | Notes |
| --- | --- | --- |
| `SCAN` | Scan request | Confirm its syntax and read-only behavior in the exact model manual before use. |
| `\ 7`, `\ 6`, `\ 5` | Select a drive address | No reply is expected by the code; a later query is used to test communication. |
| `VER` | Read firmware version | Raw response displayed. |
| `ACTIVE` | Read power-stage state | Raw response displayed; not treated as proof of successful enable without valid reply. |
| `READY` | Read software-ready/enable state | Raw response displayed; encoding needs manual confirmation. |
| `REMOTE` | Read remote/HW-enable state | Raw response displayed; this software never asserts HW Enable. |
| `DRVSTAT` | Read drive diagnostic state | Raw response displayed. |
| `ERRCODE` | Read active error code | Raw response displayed. |
| `EN` | Explicitly request software enable | Never sent at startup or while scanning; requires three safety confirmations and is followed by status reads. |
| `DIS` | Request software disable | Available for one or all configured axes. |

The enable report separates whether `EN` was sent and whether it received a
reply from the raw `READY` (software-enable), `ACTIVE` (power-stage),
`REMOTE` (HW-enable), and `ERRCODE` replies. Their exact value encodings must
be confirmed in the AX2503 manual; transmission of `EN` alone does not mean
software enable was accepted or the power stage became active.

## Enable safety

For any enable attempt, the application requires confirmation that:

1. The mechanics are secured and the motion area is clear.
2. STEP/DIR cannot issue unexpected pulses.
3. An independent hardware stop exists and has been tested.

Keep the hardware enable inactive for the initial communication tests. The
firmware does not control that input, repeat `EN` after reset, or use RS232 as
a safety stop. An enable command may still cause hazardous behavior depending
on the drive configuration, so verify all machine-specific precautions first.

## MicroPython API

The `Ax2503Controller` class can be imported for interactive use. Module-level
helpers are also provided: `send_command(command)`, `select_axis(address)`,
`scan_axes()`, `read_status(address)`, `enable_axis(address, confirmed=False)`,
`disable_axis(address)`, `enable_all(confirmed=False)`, and `disable_all()`.
`send_command("EN")` and commands beginning with `EN` are blocked; use
`enable_axis()` with explicit `confirmed=True` only after that address has
answered a read-only query and after the external safety checks.
`enable_all()` additionally requires a successful query response from all three
addresses. The confirmation argument is a software guard, not a substitute for
the interactive safety procedure.

The controller is isolated from Thonny and can later be wrapped by a USB serial
command protocol, but no LinuxCNC, HAL, Mesa, or USB host integration is
implemented in this phase.
