#!/usr/bin/env python3
"""Analyze GL.iNet Comet (GL-RM1) ATX power control board & Fingerbot implementation.

Statically extracts the USB CDC-ACM serial protocol used by GL.iNet's ATX
power control board (``/usr/sbin/atxpower`` + ``kvmd/plugins/atx/glatx.pyc``),
along with the companion Bluetooth Fingerbot dongle integration
(``etc/udev/rules.d/99-usb-auto-run.rules``, ``/etc/init.d/S99_fgb_init``,
``kvmd/apps/kvmd/api/fingerbot.pyc``).

Usage:
    uv run python3 scripts/analyze_atx_control.py [--rootfs PATH] [--write]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import tomlkit

sys.path.insert(0, str(Path(__file__).parent))

from lib.pyc_reader import read_pyc, walk_pyc_codes

DEFAULT_RESULTS_PATH = Path("results/atx_control.toml")
DEFAULT_WORK_ROOT = Path("/tmp/fw_analysis")


@dataclass(frozen=True)
class AtxWireCommand:
    """Single ASCII command in the GL.iNet ATX MCU serial protocol."""

    cli_action: str
    tx_command: str
    expected_ack: str
    notes: str = ""


@dataclass
class AtxControlAnalysis:
    """Structured static analysis of GL-RM1 ATX power board & Fingerbot control."""

    kvmd_atx_plugin_type: str = ""
    serial_device: str = ""
    helper_script: str = ""
    helper_script_size: int = 0
    uart_timeout: str = ""
    stty_flags: str = ""
    force_power_hold_ms: int = 0
    hdd_led_supported: bool = False
    power_state_codes: dict[str, str] = field(default_factory=dict)
    cli_commands: list[str] = field(default_factory=list)
    wire_commands: list[AtxWireCommand] = field(default_factory=list)
    fingerbot_usb_vid: str = ""
    fingerbot_usb_pid: str = ""
    fingerbot_product_name: str = ""
    fingerbot_udev_rule: str = ""
    fingerbot_init_script: str = ""
    fingerbot_cli_binary: str = ""
    fingerbot_api_paths: list[str] = field(default_factory=list)


def find_default_rootfs(search_root: Path = DEFAULT_WORK_ROOT) -> Path:
    """Locate extracted squashfs-root directory under *search_root*."""
    for candidate in sorted(search_root.rglob("squashfs-root")):
        if candidate.is_dir() and (candidate / "etc").is_dir():
            return candidate
    raise FileNotFoundError(
        f"Could not locate extracted squashfs-root under {search_root}. "
        "Run ./scripts/analyze.sh first or pass --rootfs."
    )


def _parse_atxpower_script(script_path: Path, analysis: AtxControlAnalysis) -> None:
    """Extract serial protocol commands, state codes, and CLI actions from atxpower."""
    text = script_path.read_text(encoding="utf-8", errors="ignore")
    analysis.helper_script = "/usr/sbin/atxpower"
    analysis.helper_script_size = script_path.stat().st_size

    if m := re.search(r"UART_WAIT_TIME=(\S+)", text):
        analysis.uart_timeout = m.group(1)
    if m := re.search(r'stty\s+-F\s+"\$\{serial_device\}"\s+([^\n]+)', text):
        analysis.stty_flags = m.group(1).strip()
    if m := re.search(r"POWER_SW_FORCE\s+(\d+)", text):
        analysis.force_power_hold_ms = int(m.group(1))

    # Extract state code mapping (0 -> off, 1 -> on, 2 -> sleep)
    for code_num, label in re.findall(r"(\d+)\)\s*\n\s*power_state=\"(\w+)\"", text):
        analysis.power_state_codes[code_num] = label

    # Extract CLI commands from if/elif dispatch
    analysis.cli_commands = re.findall(r'\[\s*"\$1"\s*==\s*"([a-z0-9_]+)"\s*\]', text)

    # Extract TX -> RCV wire protocol commands in declaration order
    tx_to_cli = {
        "GET_POWER_STATE": ("power_state", "Returns numeric state code (0=off, 1=on, 2=sleep)"),
        "POWER_SW": ("click_power_short", "Simulates short power button press"),
        "POWER_SW_FORCE": ("click_power_long", "Simulates long force-off hold (ms argument)"),
        "POWER_RESET": ("click_reset", "Simulates reset button press"),
        "GET_SN": ("get_sn", "Returns alphanumeric ATX board serial number"),
        "UPDATE": ("boot", "Switches ATX MCU into firmware bootloader/update mode"),
    }
    wire_cmds: list[AtxWireCommand] = []
    seen: set[str] = set()
    for tx_raw in re.findall(r'echo\s+-e\s+"([^"\\]+)\\n"\s*>&3', text):
        base_cmd = tx_raw.split()[0]
        if base_cmd in seen:
            continue
        seen.add(base_cmd)
        ack_match = re.search(rf'"(RCV:\s*{re.escape(base_cmd)})"', text)
        expected_ack = ack_match.group(1) if ack_match else f"RCV: {base_cmd}"
        cli_action, notes = tx_to_cli.get(base_cmd, ("unknown", ""))
        wire_cmds.append(
            AtxWireCommand(
                cli_action=cli_action,
                tx_command=tx_raw,
                expected_ack=expected_ack,
                notes=notes,
            )
        )
    analysis.wire_commands = wire_cmds


def _parse_glatx_plugin(kvmd_dir: Path, analysis: AtxControlAnalysis) -> None:
    """Extract serial device path and LED support from kvmd/plugins/atx/glatx.pyc."""
    glatx_pyc = kvmd_dir / "plugins" / "atx" / "glatx.pyc"
    if not glatx_pyc.exists():
        return
    mod = read_pyc(glatx_pyc)
    for code in walk_pyc_codes(mod):
        for const in code.consts:
            if isinstance(const, str) and const.startswith("/dev/tty"):
                analysis.serial_device = const
        if code.name == "get_state" and ("power", "hdd") in code.consts:
            # glatx only polls power_state via atxpower; hdd LED is hardcoded False
            analysis.hdd_led_supported = False


def _parse_fingerbot(rootfs: Path, kvmd_dir: Path, analysis: AtxControlAnalysis) -> None:
    """Extract Fingerbot USB BLE dongle VID:PID, init script, and API paths."""
    udev_rule = rootfs / "etc" / "udev" / "rules.d" / "99-usb-auto-run.rules"
    if udev_rule.exists():
        text = udev_rule.read_text(encoding="utf-8", errors="ignore").strip()
        analysis.fingerbot_udev_rule = "/etc/udev/rules.d/99-usb-auto-run.rules"
        if m := re.search(r'ATTR\{idVendor\}=="([0-9a-fA-F]+)"', text):
            analysis.fingerbot_usb_vid = f"0x{m.group(1).lower()}"
        if m := re.search(r'ATTR\{idProduct\}=="([0-9a-fA-F]+)"', text):
            analysis.fingerbot_usb_pid = f"0x{m.group(1).lower()}"

    if (rootfs / "etc" / "init.d" / "S99_fgb_init").exists():
        analysis.fingerbot_init_script = "/etc/init.d/S99_fgb_init"

    fgb_pyc = kvmd_dir / "apps" / "kvmd" / "api" / "fingerbot.pyc"
    if fgb_pyc.exists():
        mod = read_pyc(fgb_pyc)
        api_paths: set[str] = set()
        for code in walk_pyc_codes(mod):
            for const in code.consts:
                if not isinstance(const, str):
                    continue
                if const.startswith("/fingerbot/"):
                    api_paths.add(const)
                elif const == "/usr/sbin/fingerbot":
                    analysis.fingerbot_cli_binary = const
                elif "FGB" in const and "Dongle" in const:
                    analysis.fingerbot_product_name = const
        analysis.fingerbot_api_paths = sorted(api_paths)


def analyze_atx_control(rootfs: Path) -> AtxControlAnalysis:
    """Run complete static ATX power control analysis against *rootfs*."""
    analysis = AtxControlAnalysis()

    main_yaml = rootfs / "etc" / "kvmd" / "main.yaml"
    if main_yaml.exists():
        yml = main_yaml.read_text(encoding="utf-8", errors="ignore")
        if m := re.search(r"atx:\s*\n\s+type:\s*(\S+)", yml):
            analysis.kvmd_atx_plugin_type = m.group(1)

    atxpower = rootfs / "usr" / "sbin" / "atxpower"
    if atxpower.exists():
        _parse_atxpower_script(atxpower, analysis)

    kvmd_dir = rootfs / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    if kvmd_dir.exists():
        _parse_glatx_plugin(kvmd_dir, analysis)
        _parse_fingerbot(rootfs, kvmd_dir, analysis)

    return analysis


def build_toml(analysis: AtxControlAnalysis) -> str:
    """Serialize AtxControlAnalysis into deterministic TOML with source metadata."""
    src = "atx_control"
    method = "uv run python3 scripts/analyze_atx_control.py --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) ATX Power Control & Fingerbot Static Analysis"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("kvmd_atx_plugin_type", analysis.kvmd_atx_plugin_type),
        ("serial_device", analysis.serial_device),
        ("helper_script", analysis.helper_script),
        ("helper_script_size", analysis.helper_script_size),
        ("uart_timeout", analysis.uart_timeout),
        ("stty_flags", analysis.stty_flags),
        ("force_power_hold_ms", analysis.force_power_hold_ms),
        ("hdd_led_supported", analysis.hdd_led_supported),
        ("cli_command_count", len(analysis.cli_commands)),
        ("cli_commands", analysis.cli_commands),
        ("wire_command_count", len(analysis.wire_commands)),
        ("fingerbot_usb_vid", analysis.fingerbot_usb_vid),
        ("fingerbot_usb_pid", analysis.fingerbot_usb_pid),
        ("fingerbot_product_name", analysis.fingerbot_product_name),
        ("fingerbot_udev_rule", analysis.fingerbot_udev_rule),
        ("fingerbot_init_script", analysis.fingerbot_init_script),
        ("fingerbot_cli_binary", analysis.fingerbot_cli_binary),
        ("fingerbot_api_paths", analysis.fingerbot_api_paths),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    state_tbl = tomlkit.table()
    for code_num in sorted(analysis.power_state_codes):
        state_tbl[code_num] = analysis.power_state_codes[code_num]
    doc["power_state_codes"] = state_tbl

    doc.add(tomlkit.nl())
    aot = tomlkit.aot()
    for cmd in analysis.wire_commands:
        tbl = tomlkit.table()
        tbl["cli_action"] = cmd.cli_action
        tbl["tx_command"] = cmd.tx_command
        tbl["expected_ack"] = cmd.expected_ack
        tbl["notes"] = cmd.notes
        aot.append(tbl)
    doc["wire_commands"] = aot

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyze GL-RM1 ATX power control protocol")
    parser.add_argument("--rootfs", type=Path, default=None, help="Path to extracted squashfs-root")
    parser.add_argument("--write", action="store_true", help="Write results/atx_control.toml")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH, help="Output TOML")
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    rootfs = args.rootfs if args.rootfs is not None else find_default_rootfs()
    analysis = analyze_atx_control(rootfs)

    if args.format == "json":
        print(json.dumps(asdict(analysis), indent=2))
        return 0

    toml_text = build_toml(analysis)
    if args.write:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(toml_text, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(toml_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
