"""Tests for scripts/analyze_atx_control.py."""

from __future__ import annotations

import json
from pathlib import Path

import analyze_atx_control as mod
import pytest
import tomlkit
from lib.pyc_reader import PycCode

from tests._pyc_helpers import write_synthetic_pyc as _write_pyc

_SAMPLE_ATXPOWER = """#!/bin/bash
UART_WAIT_TIME=1s
stty -F "${serial_device}" -echo

case "$code" in
  0)
    power_state="off"
    ;;
  1)
    power_state="on"
    ;;
  2)
    power_state="sleep"
    ;;
esac

echo -e "GET_POWER_STATE\\n" >&3
grep -q "RCV: GET_POWER_STATE"
echo -e "POWER_SW\\n" >&3
grep -q "RCV: POWER_SW"
echo -e "POWER_SW_FORCE 6500\\n" >&3
grep -q "RCV: POWER_SW_FORCE"
echo -e "POWER_RESET\\n" >&3
grep -q "RCV: POWER_RESET"
echo -e "GET_SN\\n" >&3
grep -q "RCV: GET_SN"
echo -e "UPDATE\\n" >&3
grep -q "RCV: UPDATE"

if [ "$1" == "power_on" ]; then :
elif [ "$1" == "power_off" ]; then :
elif [ "$1" == "power_state" ]; then :
elif [ "$1" == "boot" ]; then :
fi
"""


def _build_synthetic_rootfs(root: Path) -> Path:
    (root / "etc" / "kvmd").mkdir(parents=True)
    (root / "etc" / "kvmd" / "main.yaml").write_text(
        "kvmd:\n  atx:\n    type: glatx\n",
        encoding="utf-8",
    )

    sbin = root / "usr" / "sbin"
    sbin.mkdir(parents=True)
    (sbin / "atxpower").write_text(_SAMPLE_ATXPOWER, encoding="utf-8")

    udev = root / "etc" / "udev" / "rules.d"
    udev.mkdir(parents=True)
    (udev / "99-usb-auto-run.rules").write_text(
        'SUBSYSTEM=="usb", ATTR{idVendor}=="2FE3", '
        'ATTR{idProduct}=="000B", RUN+="/usr/sbin/fgb_auto"\n',
        encoding="utf-8",
    )

    init_d = root / "etc" / "init.d"
    init_d.mkdir(parents=True)
    (init_d / "S99_fgb_init").write_text("#!/bin/sh\n", encoding="utf-8")

    kvmd_pkg = root / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    get_state = PycCode(
        name="get_state",
        qualname="Plugin.get_state",
        filename="glatx.py",
        code=b"",
        consts=("/dev/ttyACM0", ("power", "hdd")),
        names=(),
        varnames=(),
    )
    _write_pyc(
        kvmd_pkg / "plugins" / "atx" / "glatx.pyc",
        PycCode("<module>", "<module>", "glatx.py", b"", (get_state,), (), ()),
    )

    _write_pyc(
        kvmd_pkg / "apps" / "kvmd" / "api" / "fingerbot.pyc",
        PycCode(
            "<module>",
            "<module>",
            "fingerbot.py",
            b"",
            ("/fingerbot/click", "/fingerbot/battery", "/usr/sbin/fingerbot", "FGB01-Dongle"),
            (),
            (),
        ),
    )

    return root


def test_analyze_atx_control_extracts_protocol_and_fingerbot(tmp_path: Path) -> None:
    """analyze_atx_control should extract serial protocol, state codes, and Fingerbot metadata."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    res = mod.analyze_atx_control(rootfs)

    assert res.kvmd_atx_plugin_type == "glatx"
    assert res.serial_device == "/dev/ttyACM0"
    assert res.helper_script == "/usr/sbin/atxpower"
    assert res.helper_script_size == len(_SAMPLE_ATXPOWER.encode("utf-8"))
    assert res.uart_timeout == "1s"
    assert res.stty_flags == "-echo"
    assert res.force_power_hold_ms == 6500
    assert res.hdd_led_supported is False
    assert res.power_state_codes == {"0": "off", "1": "on", "2": "sleep"}
    assert res.cli_commands == ["power_on", "power_off", "power_state", "boot"]
    assert [c.tx_command for c in res.wire_commands] == [
        "GET_POWER_STATE",
        "POWER_SW",
        "POWER_SW_FORCE 6500",
        "POWER_RESET",
        "GET_SN",
        "UPDATE",
    ]
    assert res.wire_commands[2].expected_ack == "RCV: POWER_SW_FORCE"
    assert res.fingerbot_usb_vid == "0x2fe3"
    assert res.fingerbot_usb_pid == "0x000b"
    assert res.fingerbot_product_name == "FGB01-Dongle"
    assert res.fingerbot_udev_rule == "/etc/udev/rules.d/99-usb-auto-run.rules"
    assert res.fingerbot_init_script == "/etc/init.d/S99_fgb_init"
    assert res.fingerbot_cli_binary == "/usr/sbin/fingerbot"
    assert res.fingerbot_api_paths == ["/fingerbot/battery", "/fingerbot/click"]


def test_build_toml_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """build_toml should be deterministic and CLI should support --write and --format json."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    analysis = mod.analyze_atx_control(rootfs)
    t1 = mod.build_toml(analysis)
    t2 = mod.build_toml(analysis)
    assert t1 == t2

    parsed = tomlkit.loads(t1)
    assert parsed["serial_device"] == "/dev/ttyACM0"
    assert parsed["wire_command_count"] == 6
    assert parsed["power_state_codes"]["2"] == "sleep"

    out_path = tmp_path / "atx_control.toml"
    assert mod.main(["--rootfs", str(rootfs), "--write", "--output", str(out_path)]) == 0
    assert out_path.exists()

    assert mod.main(["--rootfs", str(rootfs), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["kvmd_atx_plugin_type"] == "glatx"


def test_find_default_rootfs(tmp_path: Path) -> None:
    """find_default_rootfs should raise when missing and locate when present."""
    with pytest.raises(FileNotFoundError):
        mod.find_default_rootfs(tmp_path)
    rootfs = tmp_path / "a" / "squashfs-root"
    (rootfs / "etc").mkdir(parents=True)
    assert mod.find_default_rootfs(tmp_path) == rootfs
