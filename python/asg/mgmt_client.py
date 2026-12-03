"""Client for the NDJSON management/telemetry channel (CDC1), protocol version 1."""
from __future__ import annotations

import json
import time

PROTO_VERSION = 1


class MgmtError(Exception):
    pass


class MgmtClient:
    def __init__(self, port, timeout: float = 2.0):
        self.port = port
        self.timeout = timeout
        self._buf = b""
        self._id = 0
        self.events: list[dict] = []

    def _read_messages(self):
        n = self.port.in_waiting
        if n:
            self._buf += self.port.read(n)
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue  # partial/garbled line: ignore

    def poll_events(self) -> list[dict]:
        """Collect asynchronous events (cmd_result, gpio_* ...)."""
        for msg in self._read_messages():
            if "evt" in msg:
                self.events.append(msg)
        out, self.events = self.events, []
        return out

    def request(self, cmd: str, **params) -> dict:
        self._id += 1
        req = {"v": PROTO_VERSION, "id": self._id, "cmd": cmd, **params}
        self.port.write(json.dumps(req, separators=(",", ":")).encode() + b"\n")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            for msg in self._read_messages():
                if msg.get("id") == self._id:
                    if not msg.get("ok"):
                        raise MgmtError(msg.get("error", "error"))
                    return msg
                if "evt" in msg:
                    self.events.append(msg)
            time.sleep(0.005)
        raise MgmtError("timeout")

    def hello(self):
        return self.request("hello")

    def status(self):
        return self.request("status")

    def drives(self):
        return self.request("drives")["drives"]

    def drive_set(self, addr: int, **fields):
        """Registry change only; never sends EN, DIS or RESET."""
        return self.request("drive_set", addr=addr, **fields)

    def poll_set(self, interval_ms: int):
        return self.request("poll_set", interval_ms=interval_ms)

    def service_exclusive(self, on: bool):
        return self.request("service_exclusive", on=on)
