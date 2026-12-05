"""Tests for scripts/analyze_usb_hid.py."""

from __future__ import annotations

import json
from pathlib import Path

import analyze_usb_hid as mod
import pytest
import tomlkit
from lib.pyc_reader import OP_LOAD_CONST, PycCode

from tests._pyc_helpers import write_synthetic_pyc as _write_pyc


def _make_load_consts_code(name: str, values: list[int]) -> PycCode:
    code_bytes = bytearray()
    for idx in range(len(values)):
        code_bytes.extend([OP_LOAD_CONST, idx])
    return PycCode(
        name=name,
        qualname=name,
        filename=f"{name}.py",
        code=bytes(code_bytes),
        consts=tuple(values),
        names=(),
        varnames=(),
    )


def _build_synthetic_rootfs(root: Path) -> Path:
    init_d = root / "etc" / "init.d"
    init_d.mkdir(parents=True)
    (init_d / "S50kvmd-otg").write_text(
        'CONFIGFS_DIR=/sys/kernel/config\nDAEMON="/usr/bin/kvmd-otg"\nmkdir -p /dev/usb-ffs\n',
        encoding="utf-8",
    )
    (init_d / "S50usbdevice").write_text("echo ffs.adb rndis uac1 uvc\n", encoding="utf-8")

    kvmd_etc = root / "etc" / "kvmd"
    kvmd_etc.mkdir(parents=True)
    (kvmd_etc / "main.yaml").write_text(
        "kvmd:\n  hid:\n    type: otg\n    mouse_alt:\n      device: /dev/hidg2\n"
        "  msd:\n    type: otg\n",
        encoding="utf-8",
    )

    kvmd_pkg = root / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    # apps/__init__.pyc with _get_config_scheme
    scheme_fn = PycCode(
        name="_get_config_scheme",
        qualname="_get_config_scheme",
        filename="__init__.py",
        code=b"",
        consts=(
            "vendor_id",
            0x38EB,
            "/proc/gl-hw-info/usb_pid",
            "manufacturer",
            "Glinet",
            "product",
            "Glinet Composite Device",
            "serial",
            "CAFEBABE",
        ),
        names=(),
        varnames=(),
    )
    _write_pyc(
        kvmd_pkg / "apps" / "__init__.pyc",
        PycCode("<module>", "<module>", "__init__.py", b"", (scheme_fn,), (), ()),
    )

    # keyboard.pyc
    kb_fn = _make_load_consts_code(
        "make_keyboard_hid", [0x01, 0x05, 0x01, 0x09, 0x06, 0x85, 0x05, 0x07, 0xC0]
    )
    _write_pyc(
        kvmd_pkg / "apps" / "otg" / "hid" / "keyboard.pyc",
        PycCode("<module>", "<module>", "keyboard.py", b"", (kb_fn,), (), ()),
    )

    # mouse.pyc
    abs_fn = _make_load_consts_code("_make_absolute_hid", [0x05, 0x01, 0x09, 0x02, 0xC0, 0xC0])
    rel_fn = _make_load_consts_code(
        "_make_relative_hid", [0x05, 0x01, 0x09, 0x02, 0x09, 0x38, 0xC0]
    )
    hwheel = (0x05, 0x0C, 0x0A, 0x38, 0x02, 0x15, 0x81, 0x25, 0x7F, 0x75, 0x08)
    _write_pyc(
        kvmd_pkg / "apps" / "otg" / "hid" / "mouse.pyc",
        PycCode("<module>", "<module>", "mouse.py", b"", (hwheel, abs_fn, rel_fn), (), ()),
    )

    # plugins/hid/otg/hid.pyc (DWC3 link_state) + sibling plugin dirs
    _write_pyc(
        kvmd_pkg / "plugins" / "hid" / "otg" / "hid.pyc",
        PycCode(
            "<module>",
            "<module>",
            "hid.py",
            b"",
            ("/sys/kernel/debug/ffd00000.dwc3/link_state",),
            (),
            (),
        ),
    )
    (kvmd_pkg / "plugins" / "hid" / "serial.pyc").write_bytes(b"")
    (kvmd_pkg / "plugins" / "hid" / "__init__.pyc").write_bytes(b"")

    # apps/otg/__main__.pyc
    _write_pyc(
        kvmd_pkg / "apps" / "otg" / "__main__.pyc",
        PycCode("<module>", "<module>", "__main__.py", b"", ("uac2", "rndis"), (), ()),
    )

    # keymaps
    km_dir = root / "usr" / "share" / "kvmd" / "keymaps"
    km_dir.mkdir(parents=True)
    for km in ("en-us", "de", "fr"):
        (km_dir / km).write_text("", encoding="utf-8")

    return root


def test_analyze_usb_hid_extracts_all_fields(tmp_path: Path) -> None:
    """analyze_usb_hid should populate gadget config, identity, descriptors, and keymaps."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    res = mod.analyze_usb_hid(rootfs)

    assert res.configfs_mount == "/sys/kernel/config"
    assert res.otg_init_script == "/etc/init.d/S50kvmd-otg"
    assert res.otg_daemon == "/usr/bin/kvmd-otg"
    assert res.functionfs_dir == "/dev/usb-ffs"
    assert res.legacy_usbdevice_script == "/etc/init.d/S50usbdevice"
    assert res.hid_type == "otg"
    assert res.msd_type == "otg"
    assert res.mouse_alt_device == "/dev/hidg2"
    assert res.dwc3_link_state_path == "/sys/kernel/debug/ffd00000.dwc3/link_state"
    assert res.vendor_id_hex == "0x38eb"
    assert res.product_id_source == "/proc/gl-hw-info/usb_pid"
    assert res.manufacturer == "Glinet"
    assert res.product == "Glinet Composite Device"
    assert res.serial == "CAFEBABE"
    assert res.gadget_functions == [
        "ffs.adb",
        "hid",
        "mass_storage",
        "rndis",
        "uac1",
        "uac2",
        "uvc",
    ]
    assert res.hid_plugins == ["otg", "serial"]
    assert res.keymaps == ["de", "en-us", "fr"]
    assert len(res.descriptors) == 3
    # Report ID placeholder 0x85 before 0x05 should have been stripped
    assert res.descriptors[0].name == "keyboard_boot"
    assert res.descriptors[0].descriptor_bytes_hex == "050109060507c0"
    assert res.horizontal_wheel_descriptor_hex == "050c0a38021581257f7508"


def test_build_toml_deterministic_and_valid(tmp_path: Path) -> None:
    """build_toml output should parse cleanly and be byte-for-byte deterministic."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    analysis = mod.analyze_usb_hid(rootfs)
    toml_a = mod.build_toml(analysis)
    toml_b = mod.build_toml(analysis)
    assert toml_a == toml_b

    parsed = tomlkit.loads(toml_a)
    assert parsed["vendor_id_hex"] == "0x38eb"
    assert parsed["vendor_id_hex_source"] == "usb_hid"
    assert parsed["keymap_count"] == 3
    assert parsed["descriptor_count"] == 3


def test_cli_write_and_json_modes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI should support --write, stdout TOML, and --format json."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    out_path = tmp_path / "out" / "usb_hid.toml"

    rc = mod.main(["--rootfs", str(rootfs), "--write", "--output", str(out_path)])
    assert rc == 0
    assert out_path.exists()
    assert 'vendor_id_hex = "0x38eb"' in out_path.read_text(encoding="utf-8")

    rc = mod.main(["--rootfs", str(rootfs), "--format", "json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["vendor_id_hex"] == "0x38eb"


def test_find_default_rootfs(tmp_path: Path) -> None:
    """find_default_rootfs should find squashfs-root or raise FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        mod.find_default_rootfs(tmp_path)

    rootfs = tmp_path / "nested" / "squashfs-root"
    (rootfs / "etc").mkdir(parents=True)
    assert mod.find_default_rootfs(tmp_path) == rootfs
