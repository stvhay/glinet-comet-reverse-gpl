"""Tests for scripts/reconstruct_build_config.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import reconstruct_build_config as mod
import tomlkit


def _populate_fixture_results(results_dir: Path) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "bsp_repos.toml").write_text(
        'kernel_repo_url = "https://github.com/gl-inet/kernel-4.19"\n'
        'kernel_head_commit = "205a688f"\n'
        'kernel_rm1_defconfig_files = ["arch/arm/configs/rv1126_gl_rm1_defconfig"]\n'
        'buildroot_repo_url = "https://github.com/gl-inet/buildroot-2018"\n'
        'buildroot_head_commit = "931056d0"\n'
        'sdk_repo_url = "https://github.com/gl-inet/glkvm-opensdk-rv1126"\n'
        'sdk_head_commit = "048e45c4"\n',
        encoding="utf-8",
    )
    (results_dir / "rootfs.toml").write_text(
        'buildroot_version = "2018.02-rc3-gd56bbacb"\n'
        'kernel_vermagic = "4.19.111 SMP preempt mod_unload ARMv7 p2v8 "\n'
        "busybox_found = true\n"
        '[[kernel_modules]]\nname = "bcmdhd.ko"\n'
        '[[shared_libraries]]\nname = "libc-2.28.so"\n',
        encoding="utf-8",
    )
    (results_dir / "kernel_upstream.toml").write_text(
        'kernel_banner = "Linux version 4.19.111 (vscode@host) '
        '(gcc version 6.3.1 20170404 (Linaro GCC 6.3-2017.05)) #1 SMP PREEMPT"\n'
        "ikconfig_embedded = false\n"
        "semantic_property_diff_count = 15\n"
        '[[missing_drivers]]\ndriver = "lt6911c"\n'
        '[[missing_drivers]]\ndriver = "gl_hw_info"\n',
        encoding="utf-8",
    )
    (results_dir / "kernel_drivers.toml").write_text(
        "gl_hw_info_function_count = 12\n"
        "lt6911c_custom_function_count = 29\n"
        "lt6911uxc_function_count = 30\n",
        encoding="utf-8",
    )
    (results_dir / "buildroot_upstream.toml").write_text(
        'rm1_defconfig_path = "configs/rockchip_rv1126_rv1109_gl_rm1_defconfig"\n'
        "busybox_config_exact_match = true\n"
        "ffmpeg_rkmpp_enabled = true\n"
        "ffmpeg_librga_enabled = true\n"
        "ffmpeg_enabled_in_rm1_defconfig = false\n"
        'ustreamer_shipped_version = "6.37"\n'
        "ustreamer_present_in_upstream_buildroot = false\n",
        encoding="utf-8",
    )
    (results_dir / "uboot.toml").write_text(
        'version = "U-Boot 2017.09-gfd8bfa2acd-dirty #vscode"\n'
        'uboot_git_commit = "fd8bfa2acd"\n'
        'boot_commands = ["bootcmd=boot_fit;", "bootdelay=1"]\n'
        'environment_variables = ["baudrate=1500000", "board=evb_rv1126"]\n'
        'httpd_server = ["httpd"]\n'
        'third_party_urls = ["https://github.com/pepe2k/u-boot_mod"]\n',
        encoding="utf-8",
    )
    (results_dir / "usb_hid.toml").write_text(
        'configfs_mount = "/sys/kernel/config"\n'
        'functionfs_dir = "/dev/usb-ffs"\n'
        'hid_type = "otg"\n'
        'msd_type = "otg"\n',
        encoding="utf-8",
    )
    (results_dir / "atx_control.toml").write_text(
        'serial_device = "/dev/ttyACM0"\n',
        encoding="utf-8",
    )


def test_reconstruct_build_config_from_fixtures(tmp_path: Path) -> None:
    """reconstruct_build_config should derive options, toolchain, and gaps from TOML caches."""
    res_dir = tmp_path / "results"
    _populate_fixture_results(res_dir)

    recon = mod.reconstruct_build_config(res_dir)
    assert recon.kernel_base_defconfig == "arch/arm/configs/rv1126_gl_rm1_defconfig"
    assert recon.kernel_toolchain_version == "6.3.1 20170404 (Linaro GCC 6.3-2017.05)"
    assert recon.kernel_ikconfig_embedded is False
    assert recon.buildroot_glibc_version == "2.28"
    assert recon.buildroot_busybox_exact_match is True
    assert recon.uboot_baudrate == 1500000
    assert recon.uboot_board == "evb_rv1126"
    assert recon.uboot_httpd_recovery is True
    assert len(recon.options) == 22
    assert len(recon.gaps) == 6

    frag = mod.render_defconfig_fragment(recon, "kernel")
    assert "CONFIG_USB_CONFIGFS_F_HID=y" in frag
    assert "# CONFIG_IKCONFIG is not set" in frag
    assert "CONFIG_BCMDHD=m" in frag


def test_build_toml_and_cli_defconfig_generation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI should emit deterministic TOML, JSON, and 3 defconfig fragment files."""
    res_dir = tmp_path / "results"
    _populate_fixture_results(res_dir)

    out_toml = tmp_path / "config_reconstruction.toml"
    frag_dir = tmp_path / "defconfigs"
    rc = mod.main(
        [
            "--results-dir",
            str(res_dir),
            "--write",
            "--output",
            str(out_toml),
            "--write-defconfigs",
            str(frag_dir),
        ]
    )
    assert rc == 0
    assert out_toml.exists()
    parsed = tomlkit.loads(out_toml.read_text(encoding="utf-8"))
    assert parsed["reconstructed_option_count"] == 22
    assert parsed["build_gap_count"] == 6
    assert (frag_dir / "rv1126_gl_rm1_reconstructed_defconfig").exists()
    assert (frag_dir / "gl_rm1_buildroot_reconstructed_defconfig").exists()
    assert (frag_dir / "rv1126_gl_rm1_uboot_reconstructed_defconfig").exists()

    rc = mod.main(["--results-dir", str(res_dir), "--format", "json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["uboot_git_commit"] == "fd8bfa2acd"
