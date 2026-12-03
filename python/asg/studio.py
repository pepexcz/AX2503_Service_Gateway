"""AX2503 Service Studio - cross-platform PyQt6 service application for the ASG.

Run:  python -m asg.studio [--sim] [--service COMx] [--mgmt COMy]
"""
from __future__ import annotations

import argparse
import sys

from PyQt6 import QtCore, QtWidgets

from .ascii_client import AsciiClient
from .mgmt_client import MgmtClient, MgmtError

MOTION_WARNING = (
    "This command can change drive configuration or cause motion.\n"
    "The service channel is NOT a safety function. Make sure the mechanics are secured, "
    "STEP/DIR is silent and an independent hardware stop works."
)
RISKY = ("EN", "J ", "OPMODE ", "SAVE", "CLRFAULT", "DIS", "T ", "MOVE")


def is_risky(cmd: str) -> bool:
    c = cmd.strip().upper()
    return c == "EN" or c.startswith(RISKY[1:]) or c == "DIS" or "=" in c


class Studio(QtWidgets.QMainWindow):
    def __init__(self, ascii_client: AsciiClient, mgmt: MgmtClient, confirm=None):
        super().__init__()
        self.setWindowTitle("AX2503 Service Studio")
        self.ascii = ascii_client
        self.mgmt = mgmt
        self.confirm = confirm or self._confirm_dialog
        tabs = QtWidgets.QTabWidget()
        self.setCentralWidget(tabs)

        self.overview = QtWidgets.QTableWidget(0, 8)
        self.overview.setHorizontalHeaderLabels(
            ["Addr", "Enabled", "Comm", "Active", "Ready", "Remote", "Errors", "Phase"])
        self.header = QtWidgets.QLabel("not connected")
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(self.header)
        lay.addWidget(self.overview)
        tabs.addTab(w, "Overview")

        self.log = QtWidgets.QPlainTextEdit(readOnly=True)
        self.input = QtWidgets.QLineEdit()
        self.input.setPlaceholderText("ASCII command, e.g. \\ 5   VER   ACTIVE")
        self.input.returnPressed.connect(self.send_line)
        t = QtWidgets.QWidget()
        tl = QtWidgets.QVBoxLayout(t)
        tl.addWidget(self.log)
        tl.addWidget(self.input)
        tabs.addTab(t, "ASCII Terminal")

        s = QtWidgets.QWidget()
        sl = QtWidgets.QFormLayout(s)
        self.exclusive = QtWidgets.QCheckBox("Exclusive service mode (pauses telemetry)")
        self.exclusive.toggled.connect(self.set_exclusive)
        self.poll = QtWidgets.QSpinBox(minimum=0, maximum=60000, value=1000)
        self.poll.setSuffix(" ms (0 = off)")
        self.poll.editingFinished.connect(self.set_poll)
        sl.addRow(self.exclusive)
        sl.addRow("Telemetry interval", self.poll)
        sl.addRow(QtWidgets.QLabel("GPIO EN/RESET requests are still executed in exclusive mode."))
        tabs.addTab(s, "Service Controls")

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def _confirm_dialog(self, cmd: str) -> bool:
        r = QtWidgets.QMessageBox.warning(
            self, "Confirm", f"{MOTION_WARNING}\n\nSend '{cmd}'?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No)
        return r == QtWidgets.QMessageBox.StandardButton.Yes

    def start(self, interval_ms=500):
        self.timer.start(interval_ms)

    def send_line(self):
        cmd = self.input.text().strip()
        if not cmd:
            return
        self.input.clear()
        if is_risky(cmd) and not self.confirm(cmd):
            self.log.appendPlainText(f"[skipped] {cmd}")
            return
        self.log.appendPlainText(f"[TX] {cmd}")
        r = self.ascii.send(cmd)
        self.log.appendPlainText(f"[RX] {r.body or '(empty)'}" + ("   [DRIVE ERROR]" if r.drive_error else "") +
                                 ("" if r.complete else "   [NO PROMPT - ambiguous]"))

    def set_exclusive(self, on):
        try:
            self.mgmt.service_exclusive(on)
        except MgmtError as e:
            self.log.appendPlainText(f"[mgmt error] {e}")

    def set_poll(self):
        try:
            self.mgmt.poll_set(self.poll.value())
        except MgmtError as e:
            self.log.appendPlainText(f"[mgmt error] {e}")

    def refresh(self):
        try:
            st = self.mgmt.status()
        except MgmtError:
            self.header.setText("gateway not responding - data invalid")
            return
        self.header.setText(f"GPIO enable={st['gpio_enable']} reset={st['gpio_reset']} "
                            f"exclusive={st['exclusive']} poll={st['poll_ms']} ms")
        self.overview.setRowCount(len(st["drives"]))
        yn = {1: "yes", 0: "no", -1: "?"}
        for r, d in enumerate(st["drives"]):
            vals = [d["addr"], "yes" if d["enabled"] else "no", "ok" if d["comm_ok"] else "-",
                    yn.get(d["active"], "?"), yn.get(d["ready"], "?"), yn.get(d["remote"], "?"),
                    {1: "ERRORS", 0: "none", -1: "?"}.get(d["errors"], "?"), d["phase"]]
            for c, v in enumerate(vals):
                self.overview.setItem(r, c, QtWidgets.QTableWidgetItem(str(v)))
        for e in self.mgmt.poll_events():
            if e["evt"].startswith("gpio_"):
                self.log.appendPlainText(f"[event] {e['evt']} {e.get('detail', '')}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", action="store_true", help="use the built-in simulator")
    ap.add_argument("--service")
    ap.add_argument("--mgmt")
    a = ap.parse_args(argv)
    app = QtWidgets.QApplication(sys.argv[:1])
    if a.sim:
        from .simulator import SimBus, SimDrive, SimGateway
        gw = SimGateway(SimBus([SimDrive(7), SimDrive(6), SimDrive(5)], selected=5))
        sp, mp = gw.cdc0, gw.cdc1
    else:
        import serial
        if not (a.service and a.mgmt):
            ap.error("--service and --mgmt are required without --sim")
        sp = serial.Serial(a.service, 115200, timeout=0.05)
        mp = serial.Serial(a.mgmt, 115200, timeout=0.05)
    w = Studio(AsciiClient(sp), MgmtClient(mp))
    w.resize(800, 500)
    w.show()
    w.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
