"""Simulator of AX2503 drives and of the ASG firmware behaviour.

IMPORTANT: this is a Python *model* used for tests of the Python API, GUI and HAL bridge.
It is NOT the firmware and simulated test results are not hardware verification.
Reply format (echo + CRLF + data + CRLF + ``-->``) follows what was observed on a real
AX2503 (firmware V6.86) over RS232; everything else is an assumption.
"""
from __future__ import annotations

import json


class SimPort:
    """pyserial-like in-memory port. Reading first lets the owner process pending input."""

    def __init__(self, owner):
        self._owner = owner
        self._rx = bytearray()   # data towards the client
        self._tx = bytearray()   # data from the client
        self.is_open = True

    def write(self, data: bytes):
        self._tx += data
        self._owner.pump()
        return len(data)

    @property
    def in_waiting(self):
        self._owner.pump()
        return len(self._rx)

    def read(self, n=1):
        self._owner.pump()
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def close(self):
        self.is_open = False

    # owner side
    def feed(self, data: bytes):
        self._rx += data

    def take_input(self) -> bytes:
        d = bytes(self._tx)
        self._tx.clear()
        return d


class SimDrive:
    def __init__(self, addr, errors=None, remote=1):
        self.addr = addr
        self.errors = list(errors or [])
        self.remote = remote
        self.active = 0
        self.opmode = 4
        self.velocity = 0
        self.log = []   # every command received (for assertions)

    @property
    def ready(self):
        return self.active

    def handle(self, cmd: str) -> bytes:
        self.log.append(cmd)
        parts = cmd.split()
        name = parts[0].upper() if parts else ""
        arg = parts[1] if len(parts) > 1 else None
        err_prefix = "\x07"
        body = None
        if name == "ADDR":
            body = str(self.addr)
        elif name == "VER":
            body = "V6.86_ND0 DRIVE Rev create.d Dec 11 06:59:45 2014"
        elif name == "ACTIVE":
            body = str(self.active)
        elif name == "READY":
            body = str(self.ready)
        elif name == "REMOTE":
            body = str(self.remote)
        elif name == "DRVSTAT":
            body = "H84000000" if self.errors else "H140A0000"
        elif name == "ERRCODE":
            body = "\r\n".join(f"{err_prefix}ERR {n} {t} !!" for n, t in self.errors) if self.errors else "no errors"
        elif name == "EN":
            if self.errors or not self.remote:
                return f"{cmd}\r\n{err_prefix}ERR [EN] cannot enable\r\n-->".encode()
            self.active = 1
            body = ""
        elif name == "DIS":
            self.active = 0
            self.velocity = 0
            body = ""
        elif name == "CLRFAULT":
            self.errors = []
            body = ""
        elif name == "OPMODE":
            if arg is None:
                body = str(self.opmode)
            else:
                self.opmode = int(arg)
                body = ""
        elif name == "J":
            if arg is None:
                body = str(self.velocity)
            elif not self.active:
                return f"{cmd}\r\n{err_prefix}ERR [J] enable the power stage first\r\n-->".encode()
            else:
                self.velocity = int(arg)
                body = ""
        if body is None:
            return f"{cmd}\r\n{err_prefix}ERR CMD ERR [{name}]\r\n-->".encode()
        return (f"{cmd}\r\n{body}\r\n-->" if body else f"{cmd}\r\n-->").encode()


class SimBus:
    """RS232 side: one connected unit, drives selected with ``\\ N``."""

    def __init__(self, drives, selected=None):
        self.drives = {d.addr: d for d in drives}
        self.selected = selected if selected in self.drives else next(iter(self.drives), None)
        self.silent = False   # simulate a dead line (timeouts)
        self.dropped = 0

    def transact(self, line: str) -> bytes:
        if self.silent:
            self.dropped += 1
            return b""
        if line.startswith("\\"):
            try:
                n = int(line[1:].strip())
            except ValueError:
                return f"{line}\r\n\x07ERR CMD ERR\r\n-->".encode()
            if n not in self.drives:
                return f"{line}\r\n\x07ERR CMD ERR\r\n-->".encode()
            self.selected = n
            return f"{line}\r\n-->".encode()
        return self.drives[self.selected].handle(line)


class SimGateway:
    """Behavioural model of the ASG firmware (GPIO FSM, registry, CDC0/CDC1)."""

    POLL_CMDS = ("ACTIVE", "READY", "REMOTE", "DRVSTAT", "ERRCODE")

    def __init__(self, bus: SimBus):
        self.bus = bus
        self.cdc0 = SimPort(self)
        self.cdc1 = SimPort(self)
        self.registry = [
            dict(addr=7, role="MASTER", name="Drive7", enabled=False, timeout_ms=800, order=0),
            dict(addr=6, role="SLAVE", name="Drive6", enabled=False, timeout_ms=800, order=1),
            dict(addr=5, role="SLAVE", name="Drive5", enabled=True, timeout_ms=800, order=2),
        ]
        self.state = {}
        self.gpio_enable = False   # level at boot is the baseline: no edge, no command
        self.gpio_reset = False
        self.exclusive = False
        self.poll_ms = 1000
        self.t = 0
        self._pumping = False
        self._line0 = b""
        self._line1 = b""
        self.sent_commands = []    # all commands the gateway put on the RS232 line

    # --- drive RS232 transaction -------------------------------------------------
    def _txn(self, addr, cmd):
        """Select the drive if needed and run ``cmd``; returns (status, raw reply)."""
        if addr is not None and self.bus.selected != addr:
            self.sent_commands.append(f"\\ {addr}")
            raw = self.bus.transact(f"\\ {addr}")
            if not raw:
                return "timeout", b""
            if b"ERR" in raw:
                return "select_failed", raw
        self.sent_commands.append(cmd)
        raw = self.bus.transact(cmd)
        return ("ok" if raw.endswith(b"-->") else "timeout"), raw

    @staticmethod
    def _body(cmd, raw):
        text = raw.decode("ascii", "replace")
        if text.endswith("-->"):
            text = text[:-3]
        first, sep, rest = text.partition("\n")
        if sep and first.strip() == cmd:
            text = rest
        return text.strip("\r\n ")

    def _st(self, addr):
        return self.state.setdefault(addr, dict(comm_ok=False, active=-1, ready=-1, remote=-1, errors=-1,
                                                drvstat="", phase="idle", timeouts=0))

    def _record(self, src, addr, cmd, status, raw):
        body = self._body(cmd, raw)
        st = self._st(addr)
        if status == "ok":
            st["comm_ok"] = True
            if cmd in ("ACTIVE", "READY", "REMOTE") and body[:1] in "01":
                st[cmd.lower()] = int(body[0])
            elif cmd == "DRVSTAT":
                st["drvstat"] = body
            elif cmd == "ERRCODE":
                st["errors"] = 0 if "no errors" in body else 1
        else:
            st["comm_ok"] = False
            st["timeouts"] += 1
        self._emit(dict(evt="cmd_result", src=src, addr=addr, cmd=cmd, status=status,
                        drive_error=b"\x07" in raw, body=body))
        return body

    # --- GPIO ---------------------------------------------------------------------
    def _ordered(self):
        return sorted((d for d in self.registry if d["enabled"]), key=lambda d: d["order"])

    def set_gpio_enable(self, level: bool):
        if level == self.gpio_enable:
            return
        self.gpio_enable = level
        self._emit(dict(evt="gpio_enable_request" if level else "gpio_disable_request", addr=-1, detail=""))
        for d in self._ordered():
            addr = d["addr"]
            cmd = "EN" if level else "DIS"
            status, raw = self._txn(addr, cmd)
            self._record("gpio", addr, cmd, status, raw)
            st = self._st(addr)
            if status != "ok":
                st["phase"] = "ambiguous_timeout" if status == "timeout" else "comm_error"
                continue
            st["phase"] = "drive_error" if b"\x07" in raw else "replied"
            status, raw = self._txn(addr, "ACTIVE")   # read-back confirms the power stage state
            self._record("gpio", addr, "ACTIVE", status, raw)
            if status == "ok":
                st["phase"] = "power_stage_active" if st["active"] == 1 else "power_stage_inactive"

    def set_gpio_reset(self, level: bool):
        if level == self.gpio_reset:
            return
        self.gpio_reset = level
        if not level:
            return
        if self.gpio_enable:
            self._emit(dict(evt="gpio_reset_ignored", addr=-1, detail="enable request active"))
            return
        self._emit(dict(evt="gpio_reset_request", addr=-1, detail=""))
        for d in self._ordered():
            status, raw = self._txn(d["addr"], "CLRFAULT")   # never followed by EN
            self._record("gpio", d["addr"], "CLRFAULT", status, raw)
            self._st(d["addr"])["phase"] = "reset_queued"

    def tick(self, ms=1000):
        """Advance time; runs one full telemetry round when polling is active."""
        self.t += ms
        if self.exclusive or not self.poll_ms:
            return
        for d in self._ordered():
            for cmd in self.POLL_CMDS:
                status, raw = self._txn(d["addr"], cmd)
                self._record("poll", d["addr"], cmd, status, raw)

    def restart(self):
        """Pico restart: GPIO levels are the new baseline; nothing is sent to the drives."""
        self.state = {}

    # --- USB CDC ----------------------------------------------------------------
    def _emit(self, obj):
        obj.update(v=1, ts=self.t)
        self.cdc1.feed(json.dumps(obj, separators=(",", ":")).encode() + b"\n")

    def pump(self):
        if self._pumping:
            return
        self._pumping = True
        try:
            self._line0 += self.cdc0.take_input()
            while True:
                idx = [i for i in (self._line0.find(b"\r"), self._line0.find(b"\n")) if i >= 0]
                if not idx:
                    break
                i = min(idx)
                line, self._line0 = self._line0[:i].decode("ascii", "replace"), self._line0[i + 1:]
                if line.strip() == "" :
                    continue
                self._service_line(line.strip())
            self._line1 += self.cdc1.take_input()
            while b"\n" in self._line1:
                raw, self._line1 = self._line1.split(b"\n", 1)
                if raw.strip():
                    self._mgmt(raw)
        finally:
            self._pumping = False

    def _service_line(self, line):
        status, raw = self._txn(None, line)
        self.cdc0.feed(raw)
        if status != "ok":
            self.cdc0.feed(b"\r\nASG: no complete reply (status 1)\r\n")
        self._emit(dict(evt="cmd_result", src="service", addr=self.bus.selected, cmd=line, status=status,
                        drive_error=b"\x07" in raw, body=self._body(line, raw)))

    def _resp(self, rid, ok=True, **kw):
        msg = dict(v=1, id=rid, ts=self.t, ok=ok)
        msg.update(kw)
        self.cdc1.feed(json.dumps(msg, separators=(",", ":")).encode() + b"\n")

    def _mgmt(self, raw):
        try:
            req = json.loads(raw.decode())
        except (ValueError, UnicodeDecodeError):
            return
        rid, cmd = req.get("id", 0), req.get("cmd")
        if req.get("v", 1) != 1:
            return self._resp(rid, False, error="unsupported_protocol_version")
        if cmd == "hello":
            self._resp(rid, fw="0.1.0-sim", proto=1, uptime_ms=self.t)
        elif cmd == "status":
            drives = []
            for d in self.registry:
                st = self._st(d["addr"])
                drives.append(dict(addr=d["addr"], enabled=d["enabled"], comm_ok=st["comm_ok"], active=st["active"],
                                   ready=st["ready"], remote=st["remote"], errors=st["errors"],
                                   drvstat=st["drvstat"], phase=st["phase"], timeouts=st["timeouts"]))
            self._resp(rid, gpio_enable=int(self.gpio_enable), gpio_reset=int(self.gpio_reset),
                       exclusive=self.exclusive, poll_ms=self.poll_ms, queue=0, drives=drives)
        elif cmd == "drives":
            self._resp(rid, drives=[dict(d) for d in self.registry])
        elif cmd == "drive_set":
            addr = req.get("addr")
            if not isinstance(addr, int) or not 0 <= addr <= 99:
                return self._resp(rid, False, error="bad_addr")
            d = next((x for x in self.registry if x["addr"] == addr), None)
            if d is None:
                if len(self.registry) >= 8:
                    return self._resp(rid, False, error="registry_full")
                d = dict(addr=addr, role="SLAVE", name=f"Drive{addr}", enabled=False, timeout_ms=800,
                         order=len(self.registry))
                self.registry.append(d)
            for k in ("enabled", "order", "timeout_ms", "name", "role"):
                if k in req:
                    d[k] = req[k]
            self._resp(rid)   # registry only: no EN/DIS/RESET is sent
        elif cmd == "poll_set":
            n = req.get("interval_ms")
            if not isinstance(n, int) or (n != 0 and not 100 <= n <= 60000):
                return self._resp(rid, False, error="bad_interval")
            self.poll_ms = n
            self._resp(rid)
        elif cmd == "service_exclusive":
            if "on" not in req:
                return self._resp(rid, False, error="missing_on")
            self.exclusive = bool(req["on"])
            self._resp(rid)
        else:
            self._resp(rid, False, error="unknown_cmd")
