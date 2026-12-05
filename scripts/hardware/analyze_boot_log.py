#!/usr/bin/env python3
"""Parse captured GL.iNet Comet (GL-RM1) UART boot logs into structured TOML/JSON.

Extracts U-Boot banner, boot mode, FIT load addresses, Linux kernel version
banner, kernel command line, DTB machine model, mounted filesystems, loaded
kernel modules, and started init services, cross-referencing committed
``results/uboot.toml`` and ``results/rootfs.toml`` caches.

Usage:
    uv run python3 scripts/hardware/analyze_boot_log.py boot.log [--write]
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
DEFAULT_OUTPUT_TOML = Path("results/boot_log_analysis.toml")

_UBOOT_RE = re.compile(r"(U-Boot\s+20\d\d\.\d\d[^\r\n]*)")
_BOOT_MODE_RE = re.compile(r"boot mode:\s*([^\r\n]+)", re.IGNORECASE)
_FIT_ADDR_RE = re.compile(r"Loading\s+(Kernel|FDT|Ramdisk|ATF|OP-TEE)[^@\r\n]*@\s*(0x[0-9a-fA-F]+)")
_LINUX_RE = re.compile(r"(Linux version [^\r\n]+)")
_CMDLINE_RE = re.compile(r"Kernel command line:\s*([^\r\n]+)")
_MACHINE_RE = re.compile(r"OF:\s*fdt:\s*Machine model:\s*([^\r\n]+)")
_MOUNT_RE = re.compile(r"VFS:\s*Mounted root \(([^)]+)\).*device\s+([^\r\n.]+)")
_MODULE_RE = re.compile(r"(?:insmod|modprobe|loading out-of-tree module)\s+([/a-zA-Z0-9_.-]+)")
_INIT_SVC_RE = re.compile(r"(?:Starting|Running)\s+([A-Za-z0-9_./-]+)(?::|\.\.\.)")


@dataclass
class BootLogAnalysis:
    """Structured data extracted from a captured GL-RM1 UART boot log."""

    log_file: str = ""
    line_count: int = 0
    uboot_version: str = ""
    boot_mode: str = ""
    kernel_banner: str = ""
    kernel_cmdline: str = ""
    machine_model: str = ""
    root_fs_type: str = ""
    root_device: str = ""
    fit_load_addresses: dict[str, str] = field(default_factory=dict)
    loaded_modules: list[str] = field(default_factory=list)
    init_services: list[str] = field(default_factory=list)
    matches_static_uboot_version: bool = False
    matches_static_kernel_version: bool = False


def _cross_reference_static(results_dir: Path | None, analysis: BootLogAnalysis) -> None:
    """Cross-check extracted banners against committed static TOML results."""
    if results_dir is None:
        return
    uboot_toml = results_dir / "uboot.toml"
    if uboot_toml.exists() and analysis.uboot_version:
        data = tomlkit.loads(uboot_toml.read_text(encoding="utf-8"))
        static_ver = str(data.get("version", ""))
        static_commit = str(data.get("uboot_git_commit", ""))
        if (static_commit and static_commit in analysis.uboot_version) or (
            static_ver
            and (static_ver in analysis.uboot_version or analysis.uboot_version in static_ver)
        ):
            analysis.matches_static_uboot_version = True

    rootfs_toml = results_dir / "rootfs.toml"
    if rootfs_toml.exists() and analysis.kernel_banner:
        data = tomlkit.loads(rootfs_toml.read_text(encoding="utf-8"))
        vermagic = str(data.get("kernel_vermagic", ""))
        kver = vermagic.split(maxsplit=1)[0] if vermagic else ""
        if kver and kver in analysis.kernel_banner:
            analysis.matches_static_kernel_version = True


def analyze_boot_log_text(
    text: str,
    log_name: str = "<stdin>",
    results_dir: Path | None = DEFAULT_RESULTS_DIR,
) -> BootLogAnalysis:
    """Parse raw UART boot log text into a BootLogAnalysis dataclass."""
    analysis = BootLogAnalysis(
        log_file=log_name,
        line_count=len(text.splitlines()),
    )

    if m := _UBOOT_RE.search(text):
        analysis.uboot_version = m.group(1).strip()
    if m := _BOOT_MODE_RE.search(text):
        analysis.boot_mode = m.group(1).strip()
    for comp, addr in _FIT_ADDR_RE.findall(text):
        analysis.fit_load_addresses[comp.lower()] = addr.lower()
    if m := _LINUX_RE.search(text):
        analysis.kernel_banner = m.group(1).strip()
    if m := _CMDLINE_RE.search(text):
        analysis.kernel_cmdline = m.group(1).strip()
    if m := _MACHINE_RE.search(text):
        analysis.machine_model = m.group(1).strip()
    if m := _MOUNT_RE.search(text):
        analysis.root_fs_type = m.group(1).strip()
        analysis.root_device = m.group(2).strip()

    seen_mods: list[str] = []
    for mod_name in _MODULE_RE.findall(text):
        clean = Path(mod_name).name
        if clean not in seen_mods:
            seen_mods.append(clean)
    analysis.loaded_modules = seen_mods

    seen_svcs: list[str] = []
    for svc in _INIT_SVC_RE.findall(text):
        if svc not in seen_svcs:
            seen_svcs.append(svc)
    analysis.init_services = seen_svcs

    _cross_reference_static(results_dir, analysis)
    return analysis


def analyze_boot_log(
    log_path: Path,
    results_dir: Path | None = DEFAULT_RESULTS_DIR,
) -> BootLogAnalysis:
    """Read *log_path* and parse its UART boot output."""
    text = log_path.read_text(encoding="utf-8", errors="ignore")
    return analyze_boot_log_text(text, log_name=log_path.name, results_dir=results_dir)


def build_toml(analysis: BootLogAnalysis) -> str:
    """Serialize BootLogAnalysis into deterministic TOML with source metadata."""
    src = "boot_log"
    method = "uv run python3 scripts/hardware/analyze_boot_log.py <boot.log>"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) Captured UART Boot Log Analysis"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("log_file", analysis.log_file),
        ("line_count", analysis.line_count),
        ("uboot_version", analysis.uboot_version),
        ("boot_mode", analysis.boot_mode),
        ("kernel_banner", analysis.kernel_banner),
        ("kernel_cmdline", analysis.kernel_cmdline),
        ("machine_model", analysis.machine_model),
        ("root_fs_type", analysis.root_fs_type),
        ("root_device", analysis.root_device),
        ("loaded_modules", analysis.loaded_modules),
        ("init_services", analysis.init_services),
        ("matches_static_uboot_version", analysis.matches_static_uboot_version),
        ("matches_static_kernel_version", analysis.matches_static_kernel_version),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    fit_tbl = tomlkit.table()
    for comp in sorted(analysis.fit_load_addresses):
        fit_tbl[comp] = analysis.fit_load_addresses[comp]
    doc["fit_load_addresses"] = fit_tbl

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Parse captured GL-RM1 UART boot log")
    parser.add_argument("log_file", type=Path, help="Path to captured UART boot log")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--write", action="store_true", help="Write results/boot_log_analysis.toml")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_TOML)
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    analysis = analyze_boot_log(args.log_file, results_dir=args.results_dir)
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
