"""Bounded UART communication helpers for a Pico connected to AX2503 drives."""

import time


AXIS_ADDRESSES = (7, 6, 5)
READ_ONLY_COMMANDS = ("VER", "ACTIVE", "READY", "REMOTE", "DRVSTAT", "ERRCODE")
MAX_LINE_LENGTH = 160


def _ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _ticks_diff(end, start):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(end, start)
    return end - start


def _sleep_ms(milliseconds):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(milliseconds)
    else:
        time.sleep(milliseconds / 1000.0)


class Ax2503Controller:
    def __init__(self, uart=None, logger=print, timeout_ms=800, quiet_ms=80):
        if uart is None:
            from machine import UART, Pin

            uart = UART(
                1,
                baudrate=9600,
                bits=8,
                parity=None,
                stop=1,
                tx=Pin(4),
                rx=Pin(5),
                flow=0,
            )
        self.uart = uart
        self.log = logger
        self.timeout_ms = timeout_ms
        self.quiet_ms = quiet_ms
        self.selected_address = None
        self.verified_addresses = set()

    def _log(self, message):
        if self.log is not None:
            self.log(message)

    @staticmethod
    def _is_error(line):
        upper = line.strip().upper()
        return (
            upper.startswith("?")
            or upper.startswith("ERROR")
            or upper.startswith("ERR ")
            or upper.startswith("ERR:")
            or upper.startswith("FAULT")
            or upper.startswith("INVALID")
        )

    def _drain_stale_rx(self):
        stale = []
        while self.uart.any():
            chunk = self.uart.read(self.uart.any())
            if not chunk:
                break
            stale.extend(chunk)
        if stale:
            text = bytes(stale).decode("ascii", "replace")
            self._log("[RX stale] " + repr(text))

    def send_command(
        self, command, expect_response=True, timeout_ms=None, allow_enable=False
    ):
        """Send one ASCII command terminated by CR and collect a bounded reply."""
        if not isinstance(command, str):
            raise TypeError("command must be a string")
        command = command.strip()
        if not command:
            raise ValueError("command must not be empty")
        if "\r" in command or "\n" in command:
            raise ValueError("command must be a single line")
        if any(ord(character) < 32 or ord(character) > 126 for character in command):
            raise ValueError("command must contain printable ASCII characters only")

        command_upper = command.upper()
        if command_upper.split()[0] == "EN" and not allow_enable:
            self._log("[BLOCKED] EN requires enable_axis() and safety confirmation")
            return {
                "command": command,
                "sent": False,
                "response_received": False,
                "lines": [],
                "raw": "",
                "timed_out": False,
                "incomplete": False,
                "echo_seen": False,
                "error": False,
                "reason": "enable_requires_confirmation",
            }

        self._drain_stale_rx()
        wire = command.encode("ascii") + b"\r"
        self.uart.write(wire)
        self._log("[TX] " + command)

        result = {
            "command": command,
            "sent": True,
            "response_received": False,
            "lines": [],
            "raw": "",
            "timed_out": False,
            "incomplete": False,
            "echo_seen": False,
            "error": False,
        }
        if not expect_response:
            return result

        timeout = self.timeout_ms if timeout_ms is None else timeout_ms
        started = _ticks_ms()
        last_rx = started
        raw_bytes = []
        line_bytes = []
        saw_input = False

        while _ticks_diff(_ticks_ms(), started) < timeout:
            available = self.uart.any()
            if available:
                chunk = self.uart.read(available)
                if chunk:
                    saw_input = True
                    last_rx = _ticks_ms()
                    for byte in chunk:
                        raw_bytes.append(byte)
                        if byte in (10, 13):
                            if line_bytes:
                                self._consume_line(line_bytes, command, result)
                                line_bytes = []
                        else:
                            line_bytes.append(byte)
                            if len(line_bytes) > MAX_LINE_LENGTH:
                                result["incomplete"] = True
                                line_bytes = line_bytes[-MAX_LINE_LENGTH:]
            elif saw_input and _ticks_diff(_ticks_ms(), last_rx) >= self.quiet_ms:
                break
            _sleep_ms(1)

        if line_bytes:
            result["incomplete"] = True
            self._consume_line(line_bytes, command, result)
        result["raw"] = bytes(raw_bytes).decode("ascii", "replace")
        result["timed_out"] = not saw_input
        result["response_received"] = bool(result["lines"])
        if (
            command_upper in READ_ONLY_COMMANDS
            and self.selected_address is not None
            and result["response_received"]
            and not result["error"]
            and not result["incomplete"]
        ):
            self.verified_addresses.add(self.selected_address)
        if result["timed_out"]:
            self._log("[TIMEOUT] no response for " + command)
        elif result["incomplete"]:
            self._log("[INCOMPLETE] response ended without a line terminator")
        return result

    def _consume_line(self, line_bytes, command, result):
        line = bytes(line_bytes).decode("ascii", "replace").strip()
        if not line:
            return
        self._log("[RX] " + line)
        if line.upper() == command.upper():
            result["echo_seen"] = True
            self._log("[INFO] command echo ignored")
            return
        result["lines"].append(line)
        if self._is_error(line):
            result["error"] = True

    def select_axis(self, address):
        self._validate_address(address)
        result = self.send_command("\\" + " " + str(address), expect_response=False)
        if result["sent"]:
            self.selected_address = address
        return result

    def scan_axes(self):
        """Issue SCAN, then probe each configured address with read-only VER."""
        scan_result = self.send_command("SCAN")
        axes = {}
        for address in AXIS_ADDRESSES:
            self.select_axis(address)
            version = self.send_command("VER")
            axes[address] = {
                "version": version,
                "responded": version["response_received"],
            }
        return {"scan": scan_result, "axes": axes}

    def read_status(self, address):
        self._validate_address(address)
        self.select_axis(address)
        status = {}
        for command in READ_ONLY_COMMANDS:
            status[command] = self.send_command(command)
        status["address"] = address
        status["responded"] = any(
            status[command]["response_received"] for command in READ_ONLY_COMMANDS
        )
        return status

    def enable_axis(self, address, confirmed=False):
        """Send EN only after explicit caller confirmation, then read back states."""
        self._validate_address(address)
        if not confirmed:
            self._log(
                "[BLOCKED] confirm secured mechanics, quiet STEP/DIR, and "
                "independent hardware stop before enabling"
            )
            return {
                "address": address,
                "sent": False,
                "reason": "safety_confirmation_required",
            }
        if address not in self.verified_addresses:
            self._log(
                "[BLOCKED] read-only communication test has not succeeded "
                "for axis " + str(address)
            )
            return {
                "address": address,
                "sent": False,
                "reason": "communication_test_required",
            }

        self.select_axis(address)
        command_result = self.send_command("EN", allow_enable=True)
        status = self.read_status(address) if command_result["sent"] else {}
        return {
            "address": address,
            "command": command_result,
            "command_sent": command_result["sent"],
            "command_response_received": command_result["response_received"],
            "response_received": command_result["response_received"],
            "ready": status.get("READY"),
            "active": status.get("ACTIVE"),
            "remote": status.get("REMOTE"),
            "error_code": status.get("ERRCODE"),
            "software_enable_reply": status.get("READY"),
            "power_stage_reply": status.get("ACTIVE"),
            "hardware_enable_reply": status.get("REMOTE"),
            "drive_error_reply": status.get("ERRCODE"),
            "status": status,
        }

    def disable_axis(self, address):
        self._validate_address(address)
        self.select_axis(address)
        return self.send_command("DIS")

    def enable_all(self, confirmed=False):
        if not confirmed:
            self._log("[BLOCKED] enable_all requires explicit safety confirmation")
            return {"sent": False, "reason": "safety_confirmation_required"}
        unverified = [
            address
            for address in AXIS_ADDRESSES
            if address not in self.verified_addresses
        ]
        if unverified:
            self._log(
                "[BLOCKED] read-only communication test required for axes "
                + str(unverified)
            )
            return {"sent": False, "reason": "communication_test_required",
                    "unverified_addresses": unverified}
        return [self.enable_axis(address, confirmed=True) for address in AXIS_ADDRESSES]

    def disable_all(self):
        return [self.disable_axis(address) for address in AXIS_ADDRESSES]

    def loopback_test(self, timeout_ms=500):
        """Check Pico UART TX-to-RX wiring; use only with the AX2503 disconnected."""
        token = b"UART_LOOPBACK\r"
        self._drain_stale_rx()
        self.uart.write(token)
        self._log("[TX] UART_LOOPBACK")
        started = _ticks_ms()
        received = bytearray()
        while _ticks_diff(_ticks_ms(), started) < timeout_ms:
            available = self.uart.any()
            if available:
                chunk = self.uart.read(available)
                if chunk:
                    received.extend(chunk)
                    if len(received) >= len(token):
                        break
            _sleep_ms(1)
        text = bytes(received).decode("ascii", "replace")
        if text:
            self._log("[RX] " + repr(text))
        passed = bytes(received) == token
        self._log("[LOOPBACK] " + ("PASS" if passed else "FAIL"))
        return {"passed": passed, "received": text}

    @staticmethod
    def _validate_address(address):
        if address not in AXIS_ADDRESSES:
            raise ValueError("address must be one of 7, 6, 5")


def send_command(command):
    """Module-level convenience API using the default Pico UART."""
    return _default_controller().send_command(command)


_controller = None


def _default_controller():
    global _controller
    if _controller is None:
        _controller = Ax2503Controller()
    return _controller


def select_axis(address):
    return _default_controller().select_axis(address)


def scan_axes():
    return _default_controller().scan_axes()


def read_status(address):
    return _default_controller().read_status(address)


def enable_axis(address, confirmed=False):
    return _default_controller().enable_axis(address, confirmed=confirmed)


def disable_axis(address):
    return _default_controller().disable_axis(address)


def enable_all(confirmed=False):
    return _default_controller().enable_all(confirmed=confirmed)


def disable_all():
    return _default_controller().disable_all()
