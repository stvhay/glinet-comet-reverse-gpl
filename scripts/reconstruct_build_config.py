#!/usr/bin/env python3
"""Reconstruct GL-RM1 kernel, Buildroot, and U-Boot build configurations from evidence.

Synthesizes deterministic build-configuration metadata and optional defconfig
fragments directly from committed TOML analysis caches (``results/bsp_repos.toml``,
``results/rootfs.toml``, ``results/kernel_upstream.toml``,
``results/kernel_drivers.toml``, ``results/buildroot_upstream.toml``,
``results/uboot.toml``, ``results/usb_hid.toml``, ``results/atx_control.toml``).

Every reconstructed Kconfig / Buildroot / U-Boot option traces to a specific
observed firmware artifact, and every remaining upstream gap is recorded as an
explicit compliance/build blocker.

Usage:
    uv run python3 scripts/reconstruct_build_config.py [--results-dir results] [--write]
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

DEFAULT_RESULTS_DIR = Path("results")
DEFAULT_OUTPUT_TOML = Path("results/config_reconstruction.toml")

_GCC_VER_RE = re.compile(r"\(gcc version ([^()]+(?:\([^)]*\))?)\)")
_GLIBC_VER_RE = re.compile(r"libc-(\d+\.\d+)\.so")


@dataclass(frozen=True)
class ReconstructedOption:
    """Single reconstructed Kconfig / BR2 / U-Boot configuration entry."""

    component: str
    symbol: str
    value: str
    evidence_source: str


@dataclass(frozen=True)
class BuildGap:
    """Documented gap between public GL.iNet sources and shipped v1.7.2 firmware."""

    component: str
    item: str
    status: str
    diy_workaround: str


@dataclass
class BuildConfigReconstruction:
    """Full Tier 3 build-configuration reconstruction summary."""

    kernel_base_defconfig: str = ""
    kernel_version_banner: str = ""
    kernel_toolchain_version: str = ""
    kernel_ikconfig_embedded: bool = False
    kernel_repo_url: str = ""
    kernel_commit: str = ""
    buildroot_base_defconfig: str = ""
    buildroot_version: str = ""
    buildroot_glibc_version: str = ""
    buildroot_busybox_exact_match: bool = False
    buildroot_repo_url: str = ""
    buildroot_commit: str = ""
    opensdk_repo_url: str = ""
    opensdk_commit: str = ""
    uboot_version: str = ""
    uboot_git_commit: str = ""
    uboot_baudrate: int = 0
    uboot_board: str = ""
    uboot_httpd_recovery: bool = False
    options: list[ReconstructedOption] = field(default_factory=list)
    gaps: list[BuildGap] = field(default_factory=list)


def _load_toml_optional(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return dict(tomlkit.loads(path.read_text(encoding="utf-8")))


def _reconstruct_kernel_options(
    rootfs: dict[str, Any],
    kernel_up: dict[str, Any],
    kernel_drv: dict[str, Any],
    usb_hid: dict[str, Any],
    atx_ctrl: dict[str, Any],
) -> list[ReconstructedOption]:
    """Derive required kernel Kconfig options from firmware evidence."""
    opts: list[ReconstructedOption] = []

    vermagic = str(rootfs.get("kernel_vermagic", ""))
    if "SMP" in vermagic:
        opts.append(ReconstructedOption("kernel", "CONFIG_SMP", "y", "rootfs.toml#kernel_vermagic"))
    if "preempt" in vermagic:
        opts.append(
            ReconstructedOption("kernel", "CONFIG_PREEMPT", "y", "rootfs.toml#kernel_vermagic")
        )
    if "mod_unload" in vermagic:
        opts.append(
            ReconstructedOption(
                "kernel", "CONFIG_MODULE_UNLOAD", "y", "rootfs.toml#kernel_vermagic"
            )
        )

    if not kernel_up.get("ikconfig_embedded", True):
        opts.append(
            ReconstructedOption(
                "kernel", "CONFIG_IKCONFIG", "n", "kernel_upstream.toml#ikconfig_embedded"
            )
        )

    modules = rootfs.get("kernel_modules", [])
    if any(isinstance(m, dict) and m.get("name") == "bcmdhd.ko" for m in modules):
        opts.append(
            ReconstructedOption("kernel", "CONFIG_BCMDHD", "m", "rootfs.toml#kernel_modules")
        )

    if kernel_drv.get("gl_hw_info_function_count", 0) > 0:
        opts.append(
            ReconstructedOption(
                "kernel", "CONFIG_GL_HW_INFO", "y", "kernel_drivers.toml#gl_hw_info_function_count"
            )
        )
    if kernel_drv.get("lt6911c_custom_function_count", 0) > 0:
        opts.append(
            ReconstructedOption(
                "kernel",
                "CONFIG_VIDEO_LT6911C",
                "y",
                "kernel_drivers.toml#lt6911c_custom_function_count",
            )
        )
    if kernel_drv.get("lt6911uxc_function_count", 0) > 0:
        opts.append(
            ReconstructedOption(
                "kernel",
                "CONFIG_VIDEO_LT6911UXC",
                "y",
                "kernel_drivers.toml#lt6911uxc_function_count",
            )
        )

    if usb_hid.get("configfs_mount"):
        opts.extend(
            [
                ReconstructedOption(
                    "kernel", "CONFIG_USB_CONFIGFS", "y", "usb_hid.toml#configfs_mount"
                ),
                ReconstructedOption(
                    "kernel", "CONFIG_USB_CONFIGFS_F_HID", "y", "usb_hid.toml#hid_type"
                ),
                ReconstructedOption(
                    "kernel", "CONFIG_USB_CONFIGFS_MASS_STORAGE", "y", "usb_hid.toml#msd_type"
                ),
            ]
        )
    if usb_hid.get("functionfs_dir"):
        opts.append(
            ReconstructedOption(
                "kernel", "CONFIG_USB_CONFIGFS_F_FS", "y", "usb_hid.toml#functionfs_dir"
            )
        )
    if str(atx_ctrl.get("serial_device", "")).startswith("/dev/ttyACM"):
        opts.append(
            ReconstructedOption("kernel", "CONFIG_USB_ACM", "y", "atx_control.toml#serial_device")
        )
    return opts


def _reconstruct_buildroot_options(
    rootfs: dict[str, Any],
    br_up: dict[str, Any],
) -> list[ReconstructedOption]:
    """Derive Buildroot configuration flags from rootfs & upstream audit evidence."""
    opts: list[ReconstructedOption] = []
    if rootfs.get("busybox_found"):
        opts.append(
            ReconstructedOption(
                "buildroot", "BR2_PACKAGE_BUSYBOX", "y", "rootfs.toml#busybox_found"
            )
        )
    if br_up.get("ffmpeg_rkmpp_enabled"):
        opts.append(
            ReconstructedOption(
                "buildroot",
                "BR2_PACKAGE_FFMPEG",
                "y",
                "buildroot_upstream.toml#ffmpeg_rkmpp_enabled",
            )
        )
        opts.append(
            ReconstructedOption(
                "buildroot",
                "BR2_PACKAGE_ROCKCHIP_MPP",
                "y",
                "buildroot_upstream.toml#ffmpeg_rkmpp_enabled",
            )
        )
    if br_up.get("ffmpeg_librga_enabled"):
        opts.append(
            ReconstructedOption(
                "buildroot",
                "BR2_PACKAGE_ROCKCHIP_RGA",
                "y",
                "buildroot_upstream.toml#ffmpeg_librga_enabled",
            )
        )
    if br_up.get("ustreamer_shipped_version"):
        opts.append(
            ReconstructedOption(
                "buildroot",
                "BR2_PACKAGE_USTREAMER",
                "y",
                "buildroot_upstream.toml#ustreamer_shipped_version",
            )
        )
    return opts


def _reconstruct_uboot_options(uboot: dict[str, Any]) -> list[ReconstructedOption]:
    """Derive U-Boot configuration flags from results/uboot.toml."""
    opts: list[ReconstructedOption] = []
    boot_cmds = [str(c) for c in uboot.get("boot_commands", [])]
    if any("boot_fit" in c for c in boot_cmds):
        opts.append(ReconstructedOption("uboot", "CONFIG_FIT", "y", "uboot.toml#boot_commands"))
    if any("bootdelay=1" in c for c in boot_cmds):
        opts.append(
            ReconstructedOption("uboot", "CONFIG_BOOTDELAY", "1", "uboot.toml#boot_commands")
        )
    if uboot.get("httpd_server"):
        opts.append(
            ReconstructedOption("uboot", "CONFIG_CMD_HTTPD", "y", "uboot.toml#httpd_server")
        )
    env_vars = [str(e) for e in uboot.get("environment_variables", [])]
    for entry in env_vars:
        if entry.startswith("baudrate="):
            opts.append(
                ReconstructedOption(
                    "uboot",
                    "CONFIG_BAUDRATE",
                    entry.split("=", 1)[1],
                    "uboot.toml#environment_variables",
                )
            )
            break
    return opts


def _collect_build_gaps(
    kernel_up: dict[str, Any],
    br_up: dict[str, Any],
    uboot: dict[str, Any],
) -> list[BuildGap]:
    """Document build gaps between published GL.iNet repos and shipped v1.7.2."""
    gaps: list[BuildGap] = []
    for drv in kernel_up.get("missing_drivers", []):
        if isinstance(drv, dict) and drv.get("driver"):
            name = str(drv["driver"])
            diy_path = (
                "diy/kernel/drivers/media/i2c/lt6911c.c"
                if name == "lt6911c"
                else "diy/kernel/drivers/misc/gl_hw_info.c"
            )
            gaps.append(
                BuildGap(
                    component="kernel",
                    item=name,
                    status="missing_from_glinet_kernel_repo",
                    diy_workaround=diy_path,
                )
            )

    if kernel_up.get("semantic_property_diff_count", 0) > 0:
        gaps.append(
            BuildGap(
                component="kernel",
                item="rv1126-gl-rm1.dts_parity_diffs",
                status="upstream_dts_drifts_from_shipped_dtb",
                diy_workaround="diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi",
            )
        )

    if not br_up.get("ustreamer_present_in_upstream_buildroot", True):
        gaps.append(
            BuildGap(
                component="buildroot",
                item="ustreamer_rv1126_backend",
                status="missing_from_glinet_buildroot_repo",
                diy_workaround="docs/diy/ustreamer-rv1126-spec.md",
            )
        )

    if not br_up.get("ffmpeg_enabled_in_rm1_defconfig", True):
        gaps.append(
            BuildGap(
                component="buildroot",
                item="ffmpeg_rkmpp_package_enable",
                status="disabled_in_published_rm1_defconfig",
                diy_workaround="Enable BR2_PACKAGE_FFMPEG + RKMPP/RGA in reconstructed defconfig",
            )
        )

    if uboot.get("third_party_urls"):
        gaps.append(
            BuildGap(
                component="uboot",
                item="pepe2k_uboot_mod_httpd_recovery",
                status="glinet_custom_httpd_recovery_in_shipped_uboot",
                diy_workaround="Use Rockchip RV1126 U-Boot 2017.09 + optional httpd recovery patch",
            )
        )
    return gaps


def reconstruct_build_config(results_dir: Path = DEFAULT_RESULTS_DIR) -> BuildConfigReconstruction:
    """Reconstruct kernel, Buildroot, and U-Boot build configurations from TOML results."""
    bsp = _load_toml_optional(results_dir / "bsp_repos.toml")
    rootfs = _load_toml_optional(results_dir / "rootfs.toml")
    kernel_up = _load_toml_optional(results_dir / "kernel_upstream.toml")
    kernel_drv = _load_toml_optional(results_dir / "kernel_drivers.toml")
    br_up = _load_toml_optional(results_dir / "buildroot_upstream.toml")
    uboot = _load_toml_optional(results_dir / "uboot.toml")
    usb_hid = _load_toml_optional(results_dir / "usb_hid.toml")
    atx_ctrl = _load_toml_optional(results_dir / "atx_control.toml")

    recon = BuildConfigReconstruction()

    defconfigs = bsp.get("kernel_rm1_defconfig_files", [])
    if isinstance(defconfigs, list) and defconfigs:
        recon.kernel_base_defconfig = str(defconfigs[0])
    recon.kernel_version_banner = str(kernel_up.get("kernel_banner", ""))
    if m := _GCC_VER_RE.search(recon.kernel_version_banner):
        recon.kernel_toolchain_version = m.group(1)
    recon.kernel_ikconfig_embedded = bool(kernel_up.get("ikconfig_embedded", False))
    recon.kernel_repo_url = str(bsp.get("kernel_repo_url", ""))
    recon.kernel_commit = str(bsp.get("kernel_head_commit", ""))

    recon.buildroot_base_defconfig = str(br_up.get("rm1_defconfig_path", ""))
    recon.buildroot_version = str(rootfs.get("buildroot_version", ""))
    recon.buildroot_busybox_exact_match = bool(br_up.get("busybox_config_exact_match", False))
    recon.buildroot_repo_url = str(bsp.get("buildroot_repo_url", ""))
    recon.buildroot_commit = str(bsp.get("buildroot_head_commit", ""))

    for lib in rootfs.get("shared_libraries", []):
        if isinstance(lib, dict) and (m := _GLIBC_VER_RE.match(str(lib.get("name", "")))):
            recon.buildroot_glibc_version = m.group(1)
            break

    recon.opensdk_repo_url = str(bsp.get("sdk_repo_url", ""))
    recon.opensdk_commit = str(bsp.get("sdk_head_commit", ""))

    recon.uboot_version = str(uboot.get("version", ""))
    recon.uboot_git_commit = str(uboot.get("uboot_git_commit", ""))
    recon.uboot_httpd_recovery = bool(uboot.get("httpd_server"))
    for env in uboot.get("environment_variables", []):
        s = str(env)
        if s.startswith("baudrate="):
            raw_baud = s.split("=", 1)[1].strip()
            if raw_baud.isdigit():
                recon.uboot_baudrate = int(raw_baud)
        elif s.startswith("board="):
            recon.uboot_board = s.split("=", 1)[1]

    recon.options = (
        _reconstruct_kernel_options(rootfs, kernel_up, kernel_drv, usb_hid, atx_ctrl)
        + _reconstruct_buildroot_options(rootfs, br_up)
        + _reconstruct_uboot_options(uboot)
    )
    recon.gaps = _collect_build_gaps(kernel_up, br_up, uboot)
    return recon


def render_defconfig_fragment(recon: BuildConfigReconstruction, component: str) -> str:
    """Render a Kconfig/Buildroot defconfig fragment for *component*."""
    lines = [
        f"# Reconstructed {component} defconfig fragment for GL.iNet Comet (GL-RM1)",
        "# Generated deterministically by scripts/reconstruct_build_config.py",
    ]
    for opt in recon.options:
        if opt.component != component:
            continue
        if opt.value == "n":
            lines.append(f"# {opt.symbol} is not set  # {opt.evidence_source}")
        else:
            lines.append(f"{opt.symbol}={opt.value}  # {opt.evidence_source}")
    return "\n".join(lines) + "\n"


def build_toml(recon: BuildConfigReconstruction) -> str:
    """Serialize BuildConfigReconstruction into deterministic TOML with source metadata."""
    src = "config_reconstruction"
    method = "uv run python3 scripts/reconstruct_build_config.py --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) Tier 3 Build Configuration Reconstruction"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("kernel_base_defconfig", recon.kernel_base_defconfig),
        ("kernel_version_banner", recon.kernel_version_banner),
        ("kernel_toolchain_version", recon.kernel_toolchain_version),
        ("kernel_ikconfig_embedded", recon.kernel_ikconfig_embedded),
        ("kernel_repo_url", recon.kernel_repo_url),
        ("kernel_commit", recon.kernel_commit),
        ("buildroot_base_defconfig", recon.buildroot_base_defconfig),
        ("buildroot_version", recon.buildroot_version),
        ("buildroot_glibc_version", recon.buildroot_glibc_version),
        ("buildroot_busybox_exact_match", recon.buildroot_busybox_exact_match),
        ("buildroot_repo_url", recon.buildroot_repo_url),
        ("buildroot_commit", recon.buildroot_commit),
        ("opensdk_repo_url", recon.opensdk_repo_url),
        ("opensdk_commit", recon.opensdk_commit),
        ("uboot_version", recon.uboot_version),
        ("uboot_git_commit", recon.uboot_git_commit),
        ("uboot_baudrate", recon.uboot_baudrate),
        ("uboot_board", recon.uboot_board),
        ("uboot_httpd_recovery", recon.uboot_httpd_recovery),
        ("reconstructed_option_count", len(recon.options)),
        ("build_gap_count", len(recon.gaps)),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    opt_aot = tomlkit.aot()
    for opt in recon.options:
        tbl = tomlkit.table()
        tbl["component"] = opt.component
        tbl["symbol"] = opt.symbol
        tbl["value"] = opt.value
        tbl["evidence_source"] = opt.evidence_source
        opt_aot.append(tbl)
    doc["options"] = opt_aot

    doc.add(tomlkit.nl())
    gap_aot = tomlkit.aot()
    for gap in recon.gaps:
        tbl = tomlkit.table()
        tbl["component"] = gap.component
        tbl["item"] = gap.item
        tbl["status"] = gap.status
        tbl["diy_workaround"] = gap.diy_workaround
        gap_aot.append(tbl)
    doc["gaps"] = gap_aot

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Reconstruct GL-RM1 build configuration from TOML")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument(
        "--write", action="store_true", help="Write results/config_reconstruction.toml"
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_TOML)
    parser.add_argument(
        "--write-defconfigs",
        type=Path,
        default=None,
        help="Optional directory to emit kernel/buildroot/uboot defconfig fragments",
    )
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    recon = reconstruct_build_config(args.results_dir)

    if args.write_defconfigs is not None:
        args.write_defconfigs.mkdir(parents=True, exist_ok=True)
        mapping = {
            "kernel": "rv1126_gl_rm1_reconstructed_defconfig",
            "buildroot": "gl_rm1_buildroot_reconstructed_defconfig",
            "uboot": "rv1126_gl_rm1_uboot_reconstructed_defconfig",
        }
        for comp, fname in mapping.items():
            (args.write_defconfigs / fname).write_text(
                render_defconfig_fragment(recon, comp), encoding="utf-8"
            )

    if args.format == "json":
        print(json.dumps(asdict(recon), indent=2))
        return 0

    toml_text = build_toml(recon)
    if args.write:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(toml_text, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(toml_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
