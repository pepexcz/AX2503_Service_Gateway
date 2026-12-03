import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PyQt6 import QtWidgets  # noqa: E402

from asg import AsciiClient, MgmtClient  # noqa: E402
from asg.simulator import SimBus, SimDrive, SimGateway  # noqa: E402
from asg.studio import Studio, is_risky  # noqa: E402


def make(confirm):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    gw = SimGateway(SimBus([SimDrive(7), SimDrive(6), SimDrive(5)], selected=5))
    w = Studio(AsciiClient(gw.cdc0), MgmtClient(gw.cdc1), confirm=confirm)
    return app, gw, w


def test_is_risky():
    assert is_risky("EN") and is_risky("J 1000") and is_risky("OPMODE 0") and is_risky("DIS")
    assert not is_risky("VER") and not is_risky("ACTIVE")


def test_overview_and_readonly_command():
    _, gw, w = make(lambda c: False)
    w.refresh()
    assert w.overview.rowCount() == 3
    w.input.setText("VER")
    w.send_line()
    assert "V6.86" in w.log.toPlainText()


def test_risky_command_requires_confirmation():
    _, gw, w = make(lambda c: False)
    w.input.setText("EN")
    w.send_line()
    assert "EN" not in gw.bus.drives[5].log and "[skipped] EN" in w.log.toPlainText()
    _, gw, w = make(lambda c: True)
    w.input.setText("EN")
    w.send_line()
    assert gw.bus.drives[5].log == ["EN"]
