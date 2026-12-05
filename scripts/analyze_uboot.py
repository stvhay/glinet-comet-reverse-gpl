#!/usr/bin/env python3
"""Analyze U-Boot bootloader information from firmware.

Usage: ./scripts/analyze_uboot.py [firmware.img] [--format FORMAT]

Outputs: TOML (default) or JSON to stdout with source metadata
         Also generates uboot-version.md for backward compatibility

This script extracts:
- U-Boot version string
- Build information
- Environment variables (if accessible)
- Boot commands
- Copyright/license information

Arguments:
    firmware.img      Path to firmware file (optional, downloads default if not provided)
    --format FORMAT   Output format: 'toml' (default) or 'json'
"""

import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.base_script import AnalysisScript
from lib.extraction import extract_gzip_at_offset, extract_strings
from lib.logging import error, info, section, success, warn
from lib.offsets import OffsetManager

# U-Boot extraction constants
UBOOT_EXTRACT_SIZE = 1000000  # Read 1MB to capture full gzip stream (decompresses to ~841KB)

# Field lists for TOML output
SIMPLE_FIELDS = [
    "firmware_file",
    "firmware_size",
    "version",
    "build_date",
    "uboot_build_date",
    "uboot_git_commit",
    "extraction_method",
    "extraction_offset",
]
COMPLEX_FIELDS = [
    "boot_commands",
    "environment_variables",
    "supported_commands",
    "copyright_license",
    "httpd_server",
    "third_party_urls",
    "recovery_modes",
]


@dataclass(slots=True)
class UBootAnalysis(AnalysisBase):
    """Results of U-Boot bootloader analysis."""

    firmware_file: str
    firmware_size: int
    version: str | None = None
    build_date: str | None = None
    uboot_build_date: str | None = None
    uboot_git_commit: str | None = None
    boot_commands: list[str] = field(default_factory=list)
    environment_variables: list[str] = field(default_factory=list)
    supported_commands: list[str] = field(default_factory=list)
    copyright_license: list[str] = field(default_factory=list)
    httpd_server: list[str] = field(default_factory=list)
    third_party_urls: list[str] = field(default_factory=list)
    recovery_modes: list[str] = field(default_factory=list)
    extraction_method: str | None = None
    extraction_offset: str | None = None

    # Source metadata for each field
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)


def run_strings(firmware: Path) -> str:
    """Run strings on firmware and return output."""
    try:
        result = subprocess.run(
            ["strings", str(firmware)],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout
    except FileNotFoundError:
        error("strings command not found")
        error("Please run this script within 'nix develop' shell")
        sys.exit(1)


# extract_gzip_at_offset and extract_strings_from_data are now imported from lib.extraction


def _populate_from_gzip_strings(
    analysis: UBootAnalysis,
    uboot_strings: list[str],
    offset_hex: str,
) -> None:
    """Populate version, build date, and extraction metadata from decompressed U-Boot strings."""
    if not analysis.version:
        for string in uboot_strings:
            if re.search(r"U-Boot [0-9]+\.[0-9]+", string):
                analysis.version = string.strip()
                analysis.add_metadata(
                    "version",
                    "gzip_extraction",
                    f"gunzip data at offset {offset_hex} | strings",
                )
                break

    for string in uboot_strings:
        if re.match(r"^\((?:[A-Za-z]+\s+)?[A-Za-z]+\s+[0-9]+", string):
            analysis.build_date = string.strip()
            analysis.add_metadata(
                "build_date",
                "gzip_extraction",
                f"gunzip data at offset {offset_hex} | strings | grep build date pattern",
            )
            break

    analysis.extraction_method = "gzip_decompression"
    analysis.extraction_offset = offset_hex
    analysis.add_metadata(
        "extraction_method",
        "binwalk",
        f"gzip decompression at offset {offset_hex}",
    )
    analysis.add_metadata("extraction_offset", "binwalk", "UBOOT_GZ_OFFSET")


def _extract_uboot_version(
    analysis: UBootAnalysis,
    firmware: Path,
    firmware_strings: str,
    offset_manager: OffsetManager,
) -> list[str]:
    """Search for U-Boot version using direct strings and gzip extraction.

    Returns the list of U-Boot strings from gzip extraction (empty if not used).
    """
    # Method 1: Search firmware directly for U-Boot strings
    for line in firmware_strings.splitlines():
        if re.search(r"U-Boot [0-9]+\.[0-9]+", line):
            analysis.version = line.strip()
            analysis.add_metadata(
                "version", "strings", "strings firmware.img | grep 'U-Boot [0-9]'"
            )
            analysis.extraction_method = "direct_strings"
            analysis.add_metadata(
                "extraction_method", "strings", "strings command on firmware image"
            )
            break

    # Method 2: Extract from gzip-compressed U-Boot binary whenever offset is known
    uboot_strings: list[str] = []
    offset_dec = offset_manager.get_dec("UBOOT_GZ")
    if offset_dec is not None:
        offset_hex = offset_manager.get_hex("UBOOT_GZ") or hex(offset_dec)
        info(f"Attempting to extract U-Boot from gzip at offset {offset_hex}")
        decompressed_data = extract_gzip_at_offset(firmware, offset_dec, UBOOT_EXTRACT_SIZE)
        if decompressed_data:
            uboot_strings = extract_strings(decompressed_data)
            _populate_from_gzip_strings(analysis, uboot_strings, offset_hex)

    # Extract git commit hash from version string (e.g., "2017.09-gfd8bfa2acd-dirty")
    if analysis.version:
        git_match = re.search(r"-g([0-9a-f]{7,40})(?:-|$|\s)", analysis.version)
        if git_match:
            analysis.uboot_git_commit = git_match.group(1)
            analysis.add_metadata(
                "uboot_git_commit",
                analysis._source.get("version", "strings"),
                "regex '-g([0-9a-f]{7,40})' on version string",
            )

    # Parse build date to cleaner format from "(Mon DD YYYY - HH:MM:SS +ZZZZ)"
    # or "(Day Mon DD YYYY - HH:MM:SS +ZZZZ)"
    if analysis.build_date:
        date_match = re.match(
            r"\(((?:[A-Za-z]+\s+)?\w+\s+\d+\s+\d{4}\s*-\s*\d{2}:\d{2}:\d{2}\s*[+-]\d{4})\)",
            analysis.build_date,
        )
        if date_match:
            analysis.uboot_build_date = date_match.group(1)
            analysis.add_metadata(
                "uboot_build_date",
                analysis._source.get("build_date", "strings"),
                "parsed from build_date field, stripped parentheses",
            )

    return uboot_strings


def _parse_uboot_strings(analysis: UBootAnalysis, uboot_strings: list[str]) -> None:
    """Parse detailed configuration from U-Boot strings."""
    section("Extracting U-Boot configuration")

    boot_commands = [s for s in uboot_strings if re.match(r"^boot(cmd|args|delay)=", s)]
    if boot_commands:
        analysis.boot_commands = boot_commands[:10]
        analysis.add_metadata(
            "boot_commands",
            "gzip_extraction",
            "strings matching '^boot(cmd|args|delay)='",
        )

    env_vars = [s for s in uboot_strings if re.match(r"^[a-z_]+=", s) and not s.startswith("boot")]
    if env_vars:
        analysis.environment_variables = env_vars[:20]
        analysis.add_metadata(
            "environment_variables",
            "gzip_extraction",
            "strings matching '^[a-z_]+=' excluding boot commands",
        )

    command_pattern = r"^(mmc|usb|tftp|nfs|dhcp|ping|md|mw|sf|nand)"
    commands = [s for s in uboot_strings if re.match(command_pattern, s)]
    if commands:
        analysis.supported_commands = sorted(set(commands))[:20]
        analysis.add_metadata(
            "supported_commands",
            "gzip_extraction",
            f"strings matching '{command_pattern}' | sort -u",
        )

    license_strings = [
        s for s in uboot_strings if re.search(r"copyright|license|\bGPL\b", s, re.IGNORECASE)
    ]
    if license_strings:
        analysis.copyright_license = license_strings[:10]
        analysis.add_metadata(
            "copyright_license",
            "gzip_extraction",
            "strings matching 'copyright|license|GPL' (case-insensitive)",
        )

    httpd_strings = [
        s
        for s in uboot_strings
        if re.search(
            r"HTTP server|start web server|httpd|HTTP ugrade|"
            r"HTTP/1\.[01] [0-9]{3}|Start HTTP server",
            s,
        )
    ]
    if httpd_strings:
        analysis.httpd_server = sorted(set(httpd_strings))[:20]
        analysis.add_metadata(
            "httpd_server",
            "gzip_extraction",
            "strings matching HTTP server/httpd/web server patterns",
        )

    urls: set[str] = set()
    for s in uboot_strings:
        for match in re.finditer(r"https?://github\.com/[\w.-]+/[\w.-]+", s):
            urls.add(match.group())
    if urls:
        analysis.third_party_urls = sorted(urls)
        analysis.add_metadata(
            "third_party_urls",
            "gzip_extraction",
            "GitHub URLs extracted from embedded HTML/strings",
        )

    recovery_strings = [s for s in uboot_strings if re.match(r"boot mode: recovery", s)]
    if recovery_strings:
        analysis.recovery_modes = sorted(set(recovery_strings))
        analysis.add_metadata(
            "recovery_modes",
            "gzip_extraction",
            "strings matching '^boot mode: recovery'",
        )


def analyze_uboot(firmware_path: str, output_dir: Path) -> UBootAnalysis:
    """Analyze U-Boot bootloader in firmware and return structured results."""
    firmware = Path(firmware_path)

    analysis = UBootAnalysis(
        firmware_file=firmware.name,
        firmware_size=firmware.stat().st_size,
    )
    analysis.add_metadata("firmware_file", "filesystem", "Path(firmware).name")
    analysis.add_metadata("firmware_size", "filesystem", "Path(firmware).stat().st_size")

    offset_manager = OffsetManager(output_dir)
    try:
        offset_manager.load_from_shell_script()
    except FileNotFoundError:
        warn("Firmware offsets not found: binwalk-offsets.sh")
        warn("Run analyze_binwalk.py first to generate offset artifacts")

    section("Extracting U-Boot version")

    firmware_strings = run_strings(firmware)
    uboot_strings = _extract_uboot_version(analysis, firmware, firmware_strings, offset_manager)

    if uboot_strings:
        _parse_uboot_strings(analysis, uboot_strings)

    if not analysis.version:
        warn("Could not extract U-Boot version")

    return analysis


def _write_uboot_strings_section(f: Any, analysis: UBootAnalysis) -> None:
    """Write U-Boot strings analysis sections (boot commands, env vars, etc.)."""
    if analysis.boot_commands:
        f.write("### Boot Commands\n")
        f.write("\n")
        f.write("```\n")
        for cmd in analysis.boot_commands:
            f.write(f"{cmd}\n")
        f.write("```\n")
        f.write("\n")

    if analysis.environment_variables:
        f.write("### Environment Variables\n")
        f.write("\n")
        f.write("```\n")
        for var in analysis.environment_variables:
            f.write(f"{var}\n")
        f.write("```\n")
        f.write("\n")

    if analysis.supported_commands:
        f.write("### Supported Commands\n")
        f.write("\n")
        f.write("```\n")
        for cmd in analysis.supported_commands:
            f.write(f"{cmd}\n")
        f.write("```\n")
        f.write("\n")

    if analysis.copyright_license:
        f.write("### Copyright/License\n")
        f.write("\n")
        f.write("```\n")
        for line in analysis.copyright_license:
            f.write(f"{line}\n")
        f.write("```\n")


def write_legacy_markdown(analysis: UBootAnalysis, output_dir: Path) -> None:
    """Write uboot-version.md for backward compatibility."""
    markdown_file = output_dir / "uboot-version.md"
    output_dir.mkdir(parents=True, exist_ok=True)

    with markdown_file.open("w") as f:
        f.write("# U-Boot Bootloader Analysis\n")
        f.write("\n")
        f.write("**GL.iNet Comet (GL-RM1) Firmware**\n")
        f.write("\n")
        f.write(f"Generated: {datetime.now(UTC).isoformat()}\n")
        f.write("\n")
        f.write("U-Boot version and configuration extracted from firmware.\n")
        f.write("\n")

        f.write("## Version Information\n")
        f.write("\n")

        if analysis.version:
            f.write(f"- **Version:** `{analysis.version}`\n")
        else:
            f.write("- **Version:** Could not extract\n")

        if analysis.build_date:
            f.write(f"- **Build:** `{analysis.build_date}`\n")

        if analysis.extraction_method:
            f.write(f"- **Extraction Method:** {analysis.extraction_method}\n")

        if analysis.extraction_offset:
            f.write(f"- **Extraction Offset:** {analysis.extraction_offset}\n")

        f.write("\n")

        f.write("## U-Boot Strings Analysis\n")
        f.write("\n")

        if analysis.boot_commands or analysis.environment_variables or analysis.supported_commands:
            _write_uboot_strings_section(f, analysis)
        else:
            f.write("*Could not extract U-Boot binary for detailed analysis*\n")

    success("Wrote uboot-version.md")


class UBootScript(AnalysisScript):
    """U-Boot analysis script."""

    def __init__(self) -> None:
        """Initialize U-Boot analysis script."""
        super().__init__(
            description="Analyze U-Boot bootloader information from firmware",
            title="U-Boot bootloader analysis",
            simple_fields=SIMPLE_FIELDS,
            complex_fields=COMPLEX_FIELDS,
        )

    def analyze(self, firmware_path: str) -> AnalysisBase:
        """Run U-Boot analysis on firmware.

        Args:
            firmware_path: Path to firmware file

        Returns:
            UBootAnalysis results
        """
        return analyze_uboot(firmware_path, self.output_dir)

    def post_process(self, analysis: AnalysisBase) -> None:
        """Generate legacy markdown file.

        Args:
            analysis: Completed U-Boot analysis
        """
        if isinstance(analysis, UBootAnalysis):
            write_legacy_markdown(analysis, self.output_dir)


if __name__ == "__main__":
    UBootScript().run()
