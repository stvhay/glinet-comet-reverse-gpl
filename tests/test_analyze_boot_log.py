"""Tests for scripts/hardware/analyze_boot_log.py."""

from __future__ import annotations

import json
from pathlib import Path

import hardware.analyze_boot_log as mod
import pytest
import tomlkit

_SAMPLE_BOOT_LOG = """
U-Boot 2017.09-gfd8bfa2acd-dirty #vscode (Nov 27 2025 - 07:36:07 +0000)
Model: Rockchip RV1126 Evaluation Board
boot mode: normal
Loading Kernel Image from 0x00208000 @ 0x02080000
Loading FDT from 0x08300000 @ 0x08300000
Starting kernel ...

[    0.000000] Booting Linux on physical CPU 0xf00
[    0.000000] Linux version 4.19.111 (vscode@d9297806fa9b) (gcc version 6.3.1) #1 SMP PREEMPT
[    0.000000] OF: fdt: Machine model: Rockchip RV1126 EVB DDR3 V13 Board
[    0.000000] Kernel command line: storagemedia=emmc root=PARTUUID=614e0000-0000-4b53
[    1.234567] VFS: Mounted root (squashfs filesystem) readonly on device 179:6.
insmod /system/lib/modules/bcmdhd.ko
Starting S50kvmd-otg: OK
Starting kvmd: OK
"""


def test_analyze_boot_log_parses_and_cross_references(tmp_path: Path) -> None:
    """analyze_boot_log should parse U-Boot/Linux fields and cross-check static TOML."""
    res_dir = tmp_path / "results"
    res_dir.mkdir()
    (res_dir / "uboot.toml").write_text(
        'version = "U-Boot 2017.09-gfd8bfa2acd-dirty #vscode"\n', encoding="utf-8"
    )
    (res_dir / "rootfs.toml").write_text(
        'kernel_vermagic = "4.19.111 SMP preempt mod_unload ARMv7 p2v8 "\n', encoding="utf-8"
    )

    log_path = tmp_path / "boot.log"
    log_path.write_text(_SAMPLE_BOOT_LOG, encoding="utf-8")

    res = mod.analyze_boot_log(log_path, results_dir=res_dir)
    assert res.log_file == "boot.log"
    assert res.uboot_version.startswith("U-Boot 2017.09-gfd8bfa2acd-dirty")
    assert res.boot_mode == "normal"
    assert res.fit_load_addresses == {"kernel": "0x02080000", "fdt": "0x08300000"}
    assert "Linux version 4.19.111" in res.kernel_banner
    assert "storagemedia=emmc" in res.kernel_cmdline
    assert res.machine_model == "Rockchip RV1126 EVB DDR3 V13 Board"
    assert res.root_fs_type == "squashfs filesystem"
    assert res.root_device == "179:6"
    assert res.loaded_modules == ["bcmdhd.ko"]
    assert res.init_services == ["S50kvmd-otg", "kvmd"]
    assert res.matches_static_uboot_version is True
    assert res.matches_static_kernel_version is True


def test_build_toml_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """build_toml should be deterministic and CLI should write TOML and JSON."""
    log_path = tmp_path / "uart.log"
    log_path.write_text(_SAMPLE_BOOT_LOG, encoding="utf-8")

    out_path = tmp_path / "boot_log_analysis.toml"
    rc = mod.main(
        [
            str(log_path),
            "--results-dir",
            str(tmp_path / "no-results"),
            "--write",
            "--output",
            str(out_path),
        ]
    )
    assert rc == 0
    assert out_path.exists()
    t1 = out_path.read_text(encoding="utf-8")
    parsed = tomlkit.loads(t1)
    assert parsed["boot_mode"] == "normal"
    assert parsed["fit_load_addresses"]["kernel"] == "0x02080000"

    rc = mod.main(
        [str(log_path), "--results-dir", str(tmp_path / "no-results"), "--format", "json"]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["loaded_modules"] == ["bcmdhd.ko"]
