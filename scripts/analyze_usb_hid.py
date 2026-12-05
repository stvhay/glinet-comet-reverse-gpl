#!/usr/bin/env python3
"""Analyze GL.iNet Comet (GL-RM1) USB OTG HID gadget implementation from extracted rootfs.

Extracts configfs/functionfs setup, USB gadget VID/PID/identity defaults, exact
USB HID 1.11 report descriptors (keyboard, absolute mouse, relative mouse,
horizontal scroll wheel), HID backends, and supported keymaps from the shipped
KVMD Python 3.12 bytecode and init scripts.

Usage:
    uv run python3 scripts/analyze_usb_hid.py [--rootfs PATH] [--write]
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

from lib.pyc_reader import (
    OP_LOAD_CONST,
    PycCode,
    decode_py312_instructions,
    read_pyc,
    walk_pyc_codes,
)

DEFAULT_RESULTS_PATH = Path("results/usb_hid.toml")
DEFAULT_WORK_ROOT = Path("/tmp/fw_analysis")
_HID_HEADER_USAGE_PAGE_GENERIC_DESKTOP = (0x05, 0x01)
_HID_REPORT_ID_TAG = 0x85
_MAX_BYTE = 0xFF
_MIN_HWHEEL_DESCRIPTOR_LEN = 10


@dataclass(frozen=True)
class HidDescriptorSpec:
    """Extracted USB HID descriptor specification from KVMD OTG bytecode."""

    name: str
    protocol: int
    subclass: int
    report_length: int
    descriptor_bytes_hex: str
    descriptor_length: int
    source_pyc: str


@dataclass
class UsbHidAnalysis:
    """Structured USB OTG HID gadget analysis derived from shipped rootfs."""

    configfs_mount: str = ""
    otg_init_script: str = ""
    otg_daemon: str = ""
    functionfs_dir: str = ""
    legacy_usbdevice_script: str = ""
    hid_type: str = ""
    msd_type: str = ""
    primary_keyboard_device: str = "/dev/hidg0"
    primary_mouse_device: str = "/dev/hidg1"
    mouse_alt_device: str = ""
    dwc3_link_state_path: str = ""
    vendor_id_hex: str = ""
    product_id_source: str = ""
    manufacturer: str = ""
    product: str = ""
    serial: str = ""
    gadget_functions: list[str] = field(default_factory=list)
    hid_plugins: list[str] = field(default_factory=list)
    keymaps: list[str] = field(default_factory=list)
    descriptors: list[HidDescriptorSpec] = field(default_factory=list)
    horizontal_wheel_descriptor_hex: str = ""


def find_default_rootfs(search_root: Path = DEFAULT_WORK_ROOT) -> Path:
    """Locate extracted squashfs-root directory under *search_root*."""
    for candidate in sorted(search_root.rglob("squashfs-root")):
        if candidate.is_dir() and (candidate / "etc").is_dir():
            return candidate
    raise FileNotFoundError(
        f"Could not locate extracted squashfs-root under {search_root}. "
        "Run ./scripts/analyze.sh first or pass --rootfs."
    )


def _extract_descriptor_from_code(
    code: PycCode,
    name: str,
    source_pyc: str,
    protocol: int,
    subclass: int,
    report_length: int,
) -> HidDescriptorSpec:
    """Extract USB HID report descriptor byte sequence from a KVMD OTG helper."""
    byte_vals = [
        code.consts[arg]
        for _, op, arg in decode_py312_instructions(code.code)
        if op == OP_LOAD_CONST
        and isinstance(code.consts[arg], int)
        and not isinstance(code.consts[arg], bool)
        and 0 <= code.consts[arg] <= _MAX_BYTE
    ]
    # Locate the HID descriptor start (0x05 0x01 = Usage Page: Generic Desktop)
    start_idx = 0
    for i in range(len(byte_vals) - 1):
        if (byte_vals[i], byte_vals[i + 1]) == _HID_HEADER_USAGE_PAGE_GENERIC_DESKTOP:
            start_idx = i
            break
    # Strip optional Report ID placeholder (0x85) inserted conditionally when report_id is set
    raw_desc = byte_vals[start_idx:]
    filtered: list[int] = []
    i = 0
    while i < len(raw_desc):
        if (
            raw_desc[i] == _HID_REPORT_ID_TAG
            and i + 1 < len(raw_desc)
            and raw_desc[i + 1] in (0x05, 0x09)
        ):
            i += 1
            continue
        filtered.append(raw_desc[i])
        i += 1

    desc_bytes = bytes(filtered)
    return HidDescriptorSpec(
        name=name,
        protocol=protocol,
        subclass=subclass,
        report_length=report_length,
        descriptor_bytes_hex=desc_bytes.hex(),
        descriptor_length=len(desc_bytes),
        source_pyc=source_pyc,
    )


def _extract_otg_scheme_defaults(kvmd_dir: Path, analysis: UsbHidAnalysis) -> None:
    """Extract default USB gadget identity fields from kvmd/apps/__init__.pyc."""
    init_pyc = kvmd_dir / "apps" / "__init__.pyc"
    if not init_pyc.exists():
        return
    mod = read_pyc(init_pyc)
    for code in walk_pyc_codes(mod):
        if code.name != "_get_config_scheme":
            continue
        consts = list(code.consts)
        for idx, item in enumerate(consts):
            if item == "vendor_id" and idx + 1 < len(consts) and isinstance(consts[idx + 1], int):
                analysis.vendor_id_hex = f"0x{consts[idx + 1]:04x}"
            elif item == "manufacturer" and idx + 1 < len(consts):
                analysis.manufacturer = str(consts[idx + 1])
            elif item == "product" and idx + 1 < len(consts):
                analysis.product = str(consts[idx + 1])
            elif item == "serial" and idx + 1 < len(consts):
                analysis.serial = str(consts[idx + 1])
            elif isinstance(item, str) and "/proc/gl-hw-info/usb_pid" in item:
                analysis.product_id_source = item


def _extract_descriptors(kvmd_dir: Path, analysis: UsbHidAnalysis) -> None:
    """Extract keyboard, absolute mouse, relative mouse, and wheel HID descriptors."""
    kb_pyc = kvmd_dir / "apps" / "otg" / "hid" / "keyboard.pyc"
    if kb_pyc.exists():
        mod = read_pyc(kb_pyc)
        for code in walk_pyc_codes(mod):
            if code.name == "make_keyboard_hid":
                analysis.descriptors.append(
                    _extract_descriptor_from_code(
                        code,
                        name="keyboard_boot",
                        source_pyc="kvmd/apps/otg/hid/keyboard.pyc",
                        protocol=1,
                        subclass=1,
                        report_length=8,
                    )
                )

    mouse_pyc = kvmd_dir / "apps" / "otg" / "hid" / "mouse.pyc"
    if mouse_pyc.exists():
        mod = read_pyc(mouse_pyc)
        for const in mod.consts:
            if (
                isinstance(const, tuple)
                and len(const) >= _MIN_HWHEEL_DESCRIPTOR_LEN
                and all(isinstance(v, int) and 0 <= v <= _MAX_BYTE for v in const)
            ):
                analysis.horizontal_wheel_descriptor_hex = bytes(const).hex()
        for code in walk_pyc_codes(mod):
            if code.name == "_make_absolute_hid":
                analysis.descriptors.append(
                    _extract_descriptor_from_code(
                        code,
                        name="mouse_absolute",
                        source_pyc="kvmd/apps/otg/hid/mouse.pyc",
                        protocol=0,
                        subclass=0,
                        report_length=7,
                    )
                )
            elif code.name == "_make_relative_hid":
                analysis.descriptors.append(
                    _extract_descriptor_from_code(
                        code,
                        name="mouse_relative",
                        source_pyc="kvmd/apps/otg/hid/mouse.pyc",
                        protocol=2,
                        subclass=1,
                        report_length=5,
                    )
                )


def _extract_dwc3_path(kvmd_dir: Path, analysis: UsbHidAnalysis) -> None:
    """Find Rockchip DWC3 debugfs/sysfs link_state path referenced by KVMD OTG HID."""
    otg_hid_dir = kvmd_dir / "plugins" / "hid" / "otg"
    if not otg_hid_dir.exists():
        return
    for pyc_path in sorted(otg_hid_dir.glob("*.pyc")):
        mod = read_pyc(pyc_path)
        for code in walk_pyc_codes(mod):
            for const in code.consts:
                if isinstance(const, str) and "dwc3" in const and "link_state" in const:
                    analysis.dwc3_link_state_path = const
                    return


def _extract_gadget_functions(
    kvmd_dir: Path,
    rootfs: Path,
    analysis: UsbHidAnalysis,
) -> list[str]:
    """Identify supported USB gadget functions from OTG bytecode, config, and init scripts."""
    known = ("hid", "mass_storage", "acm", "ecm", "rndis", "uac1", "uac2", "uvc", "ffs.adb")
    found: set[str] = set()
    if analysis.hid_type == "otg" or (kvmd_dir / "apps" / "otg" / "hid").is_dir():
        found.add("hid")
    if analysis.msd_type == "otg":
        found.add("mass_storage")

    otg_main = kvmd_dir / "apps" / "otg" / "__main__.pyc"
    if otg_main.exists():
        mod = read_pyc(otg_main)
        tokens: set[str] = set()
        for code in walk_pyc_codes(mod):
            for c in code.consts:
                if isinstance(c, str):
                    tokens.update(re.findall(r"[a-z0-9_.]+", c.lower()))
            tokens.update(n.lower() for n in code.names)
        for fn in known:
            if fn in tokens:
                found.add(fn)

    usbdev = rootfs / "etc" / "init.d" / "S50usbdevice"
    if usbdev.exists():
        text = usbdev.read_text(encoding="utf-8", errors="ignore").lower()
        script_tokens = set(re.findall(r"[a-z0-9_.]+", text))
        for fn in ("uac1", "uac2", "uvc", "ffs.adb", "rndis"):
            if fn in script_tokens:
                found.add(fn)
    return sorted(found)


def analyze_usb_hid(rootfs: Path) -> UsbHidAnalysis:
    """Run complete static USB OTG HID gadget analysis against *rootfs*."""
    analysis = UsbHidAnalysis()

    otg_init = rootfs / "etc" / "init.d" / "S50kvmd-otg"
    if otg_init.exists():
        analysis.otg_init_script = "/etc/init.d/S50kvmd-otg"
        text = otg_init.read_text(encoding="utf-8", errors="ignore")
        if m := re.search(r"CONFIGFS_DIR=(\S+)", text):
            analysis.configfs_mount = m.group(1)
        if m := re.search(r'DAEMON="([^"]+)"', text):
            analysis.otg_daemon = m.group(1)
        if "/dev/usb-ffs" in text:
            analysis.functionfs_dir = "/dev/usb-ffs"

    if (rootfs / "etc" / "init.d" / "S50usbdevice").exists():
        analysis.legacy_usbdevice_script = "/etc/init.d/S50usbdevice"

    main_yaml = rootfs / "etc" / "kvmd" / "main.yaml"
    if main_yaml.exists():
        yml = main_yaml.read_text(encoding="utf-8", errors="ignore")
        if m := re.search(r"hid:\s*\n\s+type:\s*(\S+)", yml):
            analysis.hid_type = m.group(1)
        if m := re.search(r"mouse_alt:\s*\n\s+device:\s*(\S+)", yml):
            analysis.mouse_alt_device = m.group(1)
        if m := re.search(r"msd:\s*\n\s+type:\s*(\S+)", yml):
            analysis.msd_type = m.group(1)

    kvmd_dir = rootfs / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    if kvmd_dir.exists():
        _extract_otg_scheme_defaults(kvmd_dir, analysis)
        _extract_descriptors(kvmd_dir, analysis)
        _extract_dwc3_path(kvmd_dir, analysis)
        analysis.gadget_functions = _extract_gadget_functions(kvmd_dir, rootfs, analysis)

        hid_plugins_dir = kvmd_dir / "plugins" / "hid"
        if hid_plugins_dir.exists():
            analysis.hid_plugins = sorted(
                p.stem
                for p in hid_plugins_dir.iterdir()
                if not p.name.startswith("_") and (p.is_dir() or p.suffix == ".pyc")
            )

    keymaps_dir = rootfs / "usr" / "share" / "kvmd" / "keymaps"
    if keymaps_dir.exists():
        analysis.keymaps = sorted(p.name for p in keymaps_dir.iterdir() if p.is_file())

    return analysis


def build_toml(analysis: UsbHidAnalysis) -> str:
    """Serialize UsbHidAnalysis into deterministic TOML with source metadata."""
    src = "usb_hid"
    method = "uv run python3 scripts/analyze_usb_hid.py --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) USB HID Gadget Static Analysis"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("configfs_mount", analysis.configfs_mount),
        ("otg_init_script", analysis.otg_init_script),
        ("otg_daemon", analysis.otg_daemon),
        ("functionfs_dir", analysis.functionfs_dir),
        ("legacy_usbdevice_script", analysis.legacy_usbdevice_script),
        ("hid_type", analysis.hid_type),
        ("msd_type", analysis.msd_type),
        ("primary_keyboard_device", analysis.primary_keyboard_device),
        ("primary_mouse_device", analysis.primary_mouse_device),
        ("mouse_alt_device", analysis.mouse_alt_device),
        ("dwc3_link_state_path", analysis.dwc3_link_state_path),
        ("vendor_id_hex", analysis.vendor_id_hex),
        ("product_id_source", analysis.product_id_source),
        ("manufacturer", analysis.manufacturer),
        ("product", analysis.product),
        ("serial", analysis.serial),
        ("gadget_functions", analysis.gadget_functions),
        ("hid_plugins", analysis.hid_plugins),
        ("keymap_count", len(analysis.keymaps)),
        ("keymaps", analysis.keymaps),
        ("descriptor_count", len(analysis.descriptors)),
        ("horizontal_wheel_descriptor_hex", analysis.horizontal_wheel_descriptor_hex),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    aot = tomlkit.aot()
    for desc in analysis.descriptors:
        tbl = tomlkit.table()
        tbl["name"] = desc.name
        tbl["protocol"] = desc.protocol
        tbl["subclass"] = desc.subclass
        tbl["report_length"] = desc.report_length
        tbl["descriptor_length"] = desc.descriptor_length
        tbl["descriptor_bytes_hex"] = desc.descriptor_bytes_hex
        tbl["source_pyc"] = desc.source_pyc
        aot.append(tbl)
    doc["descriptors"] = aot

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyze GL-RM1 USB HID gadget implementation")
    parser.add_argument("--rootfs", type=Path, default=None, help="Path to extracted squashfs-root")
    parser.add_argument("--write", action="store_true", help="Write results/usb_hid.toml")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH, help="Output TOML")
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    rootfs = args.rootfs if args.rootfs is not None else find_default_rootfs()
    analysis = analyze_usb_hid(rootfs)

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
