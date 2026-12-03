"""LinuxCNC HAL bridge for ASG (user-space component, read-only diagnostics).

All pins are OUTPUTS describing diagnostic data. None of them may be wired into the
motion enable chain, amp-fault-in or E-STOP (see docs). If the gateway or USB fails,
only ``comm-ok`` goes false and the data are marked invalid; nothing else changes.
"""
from __future__ import annotations

import time

from .mgmt_client import MgmtClient, MgmtError

STALE_S = 3.0


class HalBridge:
    def __init__(self, hal_module, mgmt: MgmtClient, name: str = "asg"):
        self.hal = hal_module
        self.mgmt = mgmt
        self.h = hal_module.component(name)
        self.name = name
        self.drive_addrs: list[int] = []
        self._last_ok = 0.0
        self._build_pins()

    def _build_pins(self):
        h, H = self.h, self.hal
        h.newpin("comm-ok", H.HAL_BIT, H.HAL_OUT)
        h.newpin("data-valid", H.HAL_BIT, H.HAL_OUT)
        h.newpin("all-drives-ready", H.HAL_BIT, H.HAL_OUT)   # diagnostic only
        h.newpin("any-error", H.HAL_BIT, H.HAL_OUT)
        h.newpin("gpio-enable", H.HAL_BIT, H.HAL_OUT)
        h.newpin("gpio-reset", H.HAL_BIT, H.HAL_OUT)
        h.newpin("heartbeat", H.HAL_U32, H.HAL_OUT)
        h.newpin("timeouts", H.HAL_U32, H.HAL_OUT)
        try:
            drives = self.mgmt.drives()
        except MgmtError:
            drives = [{"addr": 5}]   # gateway not reachable at startup: default drive only
        for d in drives:
            a = d["addr"]
            self.drive_addrs.append(a)
            for pin in ("active", "ready", "remote", "has-errors", "comm-ok"):
                h.newpin(f"drive{a}.{pin}", H.HAL_BIT, H.HAL_OUT)
            h.newpin(f"drive{a}.configured", H.HAL_BIT, H.HAL_OUT)
        h.ready()

    def update(self):
        h = self.h
        h["heartbeat"] = (h["heartbeat"] + 1) & 0xFFFFFFFF
        try:
            st = self.mgmt.status()
        except MgmtError:
            self._mark_invalid()
            return False
        self._last_ok = time.monotonic()
        h["comm-ok"] = True
        h["data-valid"] = True
        h["gpio-enable"] = bool(st.get("gpio_enable"))
        h["gpio-reset"] = bool(st.get("gpio_reset"))
        by_addr = {d["addr"]: d for d in st["drives"]}
        enabled = [d for d in st["drives"] if d["enabled"]]
        for a in self.drive_addrs:
            d = by_addr.get(a)
            h[f"drive{a}.configured"] = bool(d and d["enabled"])
            if not d:
                continue
            h[f"drive{a}.active"] = d["active"] == 1
            h[f"drive{a}.ready"] = d["ready"] == 1
            h[f"drive{a}.remote"] = d["remote"] == 1
            h[f"drive{a}.has-errors"] = d["errors"] == 1
            h[f"drive{a}.comm-ok"] = bool(d["comm_ok"])
        h["all-drives-ready"] = bool(enabled) and all(
            d["comm_ok"] and d["ready"] == 1 and d["errors"] == 0 for d in enabled)
        h["any-error"] = any(d["errors"] == 1 for d in enabled)
        h["timeouts"] = sum(d["timeouts"] for d in st["drives"]) & 0xFFFFFFFF
        return True

    def _mark_invalid(self):
        """Communication lost: mark data invalid; never touch anything else."""
        h = self.h
        h["comm-ok"] = False
        h["data-valid"] = False
        h["all-drives-ready"] = False
        for a in self.drive_addrs:
            h[f"drive{a}.comm-ok"] = False
