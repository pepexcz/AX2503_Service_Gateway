import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from asg import AsciiClient, MgmtClient, MgmtError  # noqa: E402
from asg import mock_hal  # noqa: E402
from asg.ascii_client import parse_reply  # noqa: E402
from asg.hal_bridge import HalBridge  # noqa: E402
from asg.simulator import SimBus, SimDrive, SimGateway  # noqa: E402


@pytest.fixture
def gw():
    drives = [SimDrive(7, errors=[(4, "feedback"), (6, "motor temperature")]), SimDrive(6), SimDrive(5)]
    return SimGateway(SimBus(drives, selected=7))


def drive(gw, addr):
    return gw.bus.drives[addr]


def test_parse_reply_strips_echo_and_prompt():
    r = parse_reply("VER", b"VER\r\nV6.86\r\n-->", True)
    assert r.body == "V6.86" and r.complete and not r.drive_error


def test_parse_reply_incomplete_and_error():
    assert not parse_reply("VER", b"VER\r\nV6", False).complete
    r = parse_reply("J 1000", b"J 1000\r\n\x07ERR [J] enable the power stage first\r\n-->", True)
    assert r.drive_error and "enable the power stage" in r.body


def test_transparent_service_channel(gw):
    c = AsciiClient(gw.cdc0)
    assert c.select(5).complete
    assert c.send("ADDR").body == "5"
    assert c.send("ERRCODE").body == "no errors"
    unknown = c.send("FOOBAR")
    assert unknown.drive_error and "CMD ERR" in unknown.body   # unknown commands are passed, not filtered


def test_boot_and_restart_send_nothing(gw):
    gw.tick(5000)  # polling reads only
    assert all(cmd not in ("EN", "DIS", "CLRFAULT") for cmd in gw.sent_commands)
    gw.restart()
    gw.set_gpio_enable(False)   # same level as baseline: no edge
    assert not any(cmd in ("EN", "DIS") for cmd in gw.sent_commands)


def test_enable_edge_enables_only_configured_drive_and_confirms(gw):
    gw.set_gpio_enable(True)
    assert drive(gw, 5).log == ["EN", "ACTIVE"]
    assert drive(gw, 6).log == [] and drive(gw, 7).log == []
    st = MgmtClient(gw.cdc1).status()
    d5 = next(d for d in st["drives"] if d["addr"] == 5)
    assert d5["active"] == 1 and d5["phase"] == "power_stage_active"


def test_stable_level_does_not_repeat(gw):
    gw.set_gpio_enable(True)
    n = drive(gw, 5).log.count("EN")
    gw.set_gpio_enable(True)
    gw.tick(0)
    assert drive(gw, 5).log.count("EN") == n == 1


def test_disable_edge(gw):
    gw.set_gpio_enable(True)
    gw.set_gpio_enable(False)
    assert drive(gw, 5).active == 0 and "DIS" in drive(gw, 5).log


def test_sending_en_is_not_confirmation(gw):
    drive(gw, 5).remote = 0   # drive refuses EN
    gw.set_gpio_enable(True)
    c = MgmtClient(gw.cdc1)
    st = c.status()
    d5 = next(d for d in st["drives"] if d["addr"] == 5)
    assert d5["phase"] == "power_stage_inactive" and d5["active"] == 0
    assert any(e.get("evt") == "cmd_result" and e["cmd"] == "EN" and e["drive_error"] for e in c.poll_events())


def test_reset_is_single_shot_without_following_en(gw):
    drive(gw, 5).errors = [(4, "feedback")]
    gw.set_gpio_reset(True)
    assert drive(gw, 5).log == ["CLRFAULT"] and drive(gw, 5).errors == []
    assert "EN" not in drive(gw, 5).log


def test_reset_ignored_while_enable_requested(gw):
    gw.set_gpio_enable(True)
    gw.set_gpio_reset(True)
    assert "CLRFAULT" not in drive(gw, 5).log


def test_registry_change_sends_no_commands_and_configures_group_order(gw):
    c = MgmtClient(gw.cdc1)
    before = list(gw.sent_commands)
    c.drive_set(6, enabled=True, order=0)
    c.drive_set(5, order=1)
    c.drive_set(7, enabled=True, order=2)
    assert gw.sent_commands == before
    gw.bus.drives[7].errors = []   # master healthy for this test
    gw.set_gpio_enable(True)
    en_order = [a for a in (6, 5, 7) if "EN" in drive(gw, a).log]
    assert en_order == [6, 5, 7]
    assert [x for x in gw.sent_commands if x.startswith("\\")] == ["\\ 6", "\\ 5", "\\ 7"]


def test_dead_line_is_ambiguous_not_failure_of_others(gw):
    gw.bus.silent = True
    gw.set_gpio_enable(True)
    st = MgmtClient(gw.cdc1).status()
    d5 = next(d for d in st["drives"] if d["addr"] == 5)
    assert d5["phase"] == "ambiguous_timeout" and not d5["comm_ok"]


def test_mgmt_errors(gw):
    c = MgmtClient(gw.cdc1)
    with pytest.raises(MgmtError):
        c.request("nope")
    with pytest.raises(MgmtError):
        c.poll_set(5)
    with pytest.raises(MgmtError):
        c.drive_set(500)
    assert c.hello()["proto"] == 1


def test_events_are_ndjson_with_version(gw):
    gw.set_gpio_enable(True)
    raw = bytes(gw.cdc1._rx).decode().splitlines()
    assert raw and all(json.loads(x)["v"] == 1 for x in raw)


def test_hal_bridge_pins_and_invalid_on_loss(gw):
    hal = mock_hal
    c = MgmtClient(gw.cdc1)
    b = HalBridge(hal, c)
    gw.tick(1000)
    assert b.update()
    assert b.h["comm-ok"] and b.h["data-valid"]
    assert b.h["drive5.ready"] is False and b.h["drive5.has-errors"] is False
    assert not b.h["drive7.configured"]
    gw.set_gpio_enable(True)
    gw.tick(1000)
    b.update()
    assert b.h["drive5.active"] and b.h["drive5.ready"] and b.h["all-drives-ready"]

    class Dead:
        in_waiting = 0

        def write(self, d):
            pass

        def read(self, n):
            return b""

    b.mgmt = MgmtClient(Dead(), timeout=0.05)
    assert not b.update()
    assert not b.h["comm-ok"] and not b.h["data-valid"] and not b.h["all-drives-ready"]


def test_hal_pins_are_outputs_only():
    gw = SimGateway(SimBus([SimDrive(5)]))
    b = HalBridge(mock_hal, MgmtClient(gw.cdc1))
    assert all(d == mock_hal.HAL_OUT for d in b.h.dirs.values())
