"""Host-side tests using a fake UART; no Pico or drive hardware is needed."""

import unittest

from ax2503 import Ax2503Controller


class FakeUART:
    def __init__(self, responses=None, echo=False):
        self.responses = responses or {}
        self.echo = echo
        self.rx = bytearray()
        self.tx = []

    def any(self):
        return len(self.rx)

    def read(self, size=None):
        if size is None:
            size = len(self.rx)
        size = min(size, len(self.rx))
        data = bytes(self.rx[:size])
        del self.rx[:size]
        return data

    def write(self, data):
        self.tx.append(bytes(data))
        command = bytes(data).rstrip(b"\r").decode("ascii")
        if self.echo:
            self.rx.extend(command.encode("ascii") + b"\r\n")
        response = self.responses.get(command)
        if response is not None:
            self.rx.extend(response.encode("ascii"))
        return len(data)


class Ax2503Tests(unittest.TestCase):
    def test_command_adds_cr_and_ignores_echo(self):
        uart = FakeUART({"ACTIVE": "ACTIVE 0\r\n"}, echo=True)
        controller = Ax2503Controller(
            uart, logger=None, timeout_ms=3, quiet_ms=1
        )
        result = controller.send_command("ACTIVE")
        self.assertEqual(uart.tx, [b"ACTIVE\r"])
        self.assertEqual(result["lines"], ["ACTIVE 0"])
        self.assertTrue(result["echo_seen"])
        self.assertFalse(result["timed_out"])

    def test_timeout_is_reported(self):
        controller = Ax2503Controller(FakeUART(), logger=None, timeout_ms=5)
        result = controller.send_command("VER")
        self.assertTrue(result["timed_out"])
        self.assertFalse(result["response_received"])

    def test_non_ascii_command_is_rejected_without_transmission(self):
        uart = FakeUART()
        controller = Ax2503Controller(uart, logger=None)
        with self.assertRaises(ValueError):
            controller.send_command("VÉR")
        self.assertEqual(uart.tx, [])

    def test_address_selection_does_not_wait_for_reply(self):
        uart = FakeUART()
        controller = Ax2503Controller(uart, logger=None)
        result = controller.select_axis(7)
        self.assertEqual(uart.tx, [b"\\ 7\r"])
        self.assertTrue(result["sent"])
        self.assertFalse(result["timed_out"])

    def test_enable_is_blocked_without_confirmation_and_direct_en_is_blocked(self):
        uart = FakeUART()
        controller = Ax2503Controller(uart, logger=None)
        blocked_api = controller.enable_axis(7)
        blocked_raw = controller.send_command("EN")
        blocked_with_argument = controller.send_command("EN 7")
        self.assertFalse(blocked_api["sent"])
        self.assertFalse(blocked_raw["sent"])
        self.assertFalse(blocked_with_argument["sent"])
        self.assertEqual(uart.tx, [])

    def test_enable_requires_successful_read_only_probe(self):
        uart = FakeUART({"VER": "AX2503 1.0\r\n"})
        controller = Ax2503Controller(
            uart, logger=None, timeout_ms=3, quiet_ms=1
        )
        blocked = controller.enable_axis(7, confirmed=True)
        self.assertEqual(blocked["reason"], "communication_test_required")
        self.assertNotIn(b"EN\r", uart.tx)
        controller.select_axis(7)
        controller.send_command("VER")
        enabled = controller.enable_axis(7, confirmed=True)
        self.assertTrue(enabled["command"]["sent"])

    def test_enable_confirmation_sends_en_then_reads_back(self):
        uart = FakeUART(
            {
                "VER": "AX2503 1.0\r\n",
                "EN": "OK\r\n",
                "READY": "READY 1\r\n",
                "ACTIVE": "ACTIVE 0\r\n",
                "REMOTE": "REMOTE 0\r\n",
                "DRVSTAT": "DRVSTAT 0\r\n",
                "ERRCODE": "ERRCODE 0\r\n",
            }
        )
        controller = Ax2503Controller(uart, logger=None, quiet_ms=1)
        controller.select_axis(7)
        controller.send_command("VER")
        result = controller.enable_axis(7, confirmed=True)
        self.assertIn(b"EN\r", uart.tx)
        self.assertIn(b"ACTIVE\r", uart.tx)
        self.assertEqual(result["active"]["lines"], ["ACTIVE 0"])
        self.assertEqual(result["ready"]["lines"], ["READY 1"])

    def test_error_and_incomplete_reply_are_reported(self):
        uart = FakeUART({"VER": "ERROR unknown command"})
        controller = Ax2503Controller(uart, logger=None, quiet_ms=1)
        result = controller.send_command("VER")
        self.assertTrue(result["error"])
        self.assertTrue(result["incomplete"])


if __name__ == "__main__":
    unittest.main()
