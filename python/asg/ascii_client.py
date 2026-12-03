"""Client for the transparent ASCII service channel (CDC0).

The gateway forwards every line to the drive unchanged and returns the original reply:
echo of the command, reply text and the ``-->`` prompt that terminates a transaction.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

PROMPT = b"-->"


@dataclass
class AsciiReply:
    command: str
    raw: bytes
    body: str          # reply without echo and prompt
    complete: bool     # prompt received
    drive_error: bool  # BEL (0x07) in reply: the drive reported an error

    @property
    def lines(self):
        return [ln for ln in self.body.splitlines() if ln.strip()]


def parse_reply(command: str, raw: bytes, complete: bool) -> AsciiReply:
    text = raw.decode("ascii", errors="replace")
    if complete and text.endswith("-->"):
        text = text[:-3]
    first, sep, rest = text.partition("\n")
    if sep and first.strip("\r\x07 ") == command.strip():
        text = rest
    elif not sep and text.strip() == command.strip():
        text = ""
    return AsciiReply(command, raw, text.strip("\r\n "), complete, b"\x07" in raw)


class AsciiClient:
    def __init__(self, port, timeout: float = 2.5):
        """``port`` is a pyserial-like object (write, read, in_waiting)."""
        self.port = port
        self.timeout = timeout

    def send(self, command: str, timeout: float | None = None) -> AsciiReply:
        """Send one line and collect the reply until the prompt or timeout.

        A reply without prompt is ``complete=False`` (ambiguous); callers must not
        retry write or motion commands automatically.
        """
        if self.port.in_waiting:
            self.port.read(self.port.in_waiting)
        self.port.write(command.encode("ascii") + b"\r")
        deadline = time.monotonic() + (timeout or self.timeout)
        buf = b""
        while time.monotonic() < deadline:
            n = self.port.in_waiting
            if n:
                buf += self.port.read(n)
                if buf.endswith(PROMPT):
                    return parse_reply(command, buf, True)
            else:
                time.sleep(0.005)
        return parse_reply(command, buf, False)

    def select(self, address: int) -> AsciiReply:
        return self.send(f"\\ {address}")
