#!/usr/bin/env python3
"""Analyze root filesystem contents.

Usage: ./scripts/analyze_rootfs.py [firmware.img] [--format FORMAT]

Outputs: TOML (default) or JSON to stdout with source metadata

This script performs GPL compliance analysis by:
- Extracting SquashFS filesystem from firmware
- Analyzing filesystem structure and contents
- Identifying GPL-licensed binaries
- Listing packages and versions
- Parsing license files
- Outputting structured data with source tracking
"""

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.base_script import AnalysisScript
from lib.finders import (
    find_files,
    get_file_size,
    get_relative_path,
)
from lib.logging import section, warn

# Constants
MAX_LICENSE_FILE_SIZE = 100000
MAX_LICENSE_FILES = 50
MAX_LICENSE_PREVIEW_LINES = 50


@dataclass(frozen=True, slots=True)
class KernelModule:
    """A kernel module (.ko file) found in the filesystem."""

    name: str
    path: str
    size: int


@dataclass(frozen=True, slots=True)
class SharedLibrary:
    """A shared library (.so file) found in the filesystem."""

    name: str
    path: str
    size: int


@dataclass(frozen=True, slots=True)
class GplBinary:
    """A GPL-licensed binary found in the filesystem."""

    name: str
    path: str
    license: str
    version: str | None = None


@dataclass(frozen=True, slots=True)
class LicenseFile:
    """A license or copyright file found in the filesystem."""

    path: str
    content_preview: str  # First 50 lines


@dataclass(frozen=True, slots=True)
class DetectedLicense:
    """A detected license from library name or file analysis."""

    component: str
    license: str
    detection_method: str


@dataclass(frozen=True, slots=True)
class LibraryVersion:
    """A library with extracted version information."""

    name: str
    version: str | None
    soname: str


# Library version extraction patterns: (name, glob_pattern, regex_pattern or None for presence-only)
LIBRARY_PATTERNS: list[tuple[str, str, str | None]] = [
    ("glibc", "libc.so*", r"GNU C Library.*?(\d+\.\d+)"),
    ("libavcodec", "libavcodec.so*", r"Lavc(\d+\.\d+\.\d+)"),
    ("libavutil", "libavutil.so*", r"Lavu(\d+\.\d+\.\d+)"),
    ("GLib", "libglib-2.0.so*", r"GLib[- ](\d+\.\d+\.\d+)"),
    ("D-Bus", "libdbus-1.so*", r"D-Bus[- ](\d+\.\d+\.\d+)"),
    ("BlueZ", "libbluetooth.so*", r"BlueZ[- ](\d+\.\d+\.\d+)"),
    ("libcurl", "libcurl.so*", r"libcurl/(\d+\.\d+\.\d+)"),
    ("OpenSSL", "libssl.so*", r"OpenSSL\s+(\d+\.\d+\.\d+\w*)"),
    ("GnuTLS", "libgnutls.so*", r"GnuTLS[- ](\d+\.\d+\.\d+)"),
    ("nettle", "libnettle.so*", r"nettle[- ](\d+\.\d+)"),
    ("libevent", "libevent-*.so*", r"libevent[- /](\d+\.\d+\.\d+)"),
    ("libmad", "libmad.so*", r"libmad[- ](\d+\.\d+\.\d+)"),
    ("live555", "libliveMedia.so*", None),
]


@dataclass(slots=True)
class RootfsAnalysis(AnalysisBase):
    """Results of root filesystem analysis."""

    firmware_file: str
    rootfs_path: str
    os_name: str | None = None
    os_version: str | None = None
    os_pretty_name: str | None = None
    buildroot_version: str | None = None
    kernel_version: str | None = None
    kernel_vermagic: str | None = None
    kernel_modules_count: int = 0
    shared_libraries_count: int = 0
    busybox_found: bool = False
    busybox_version: str | None = None
    busybox_build_date: str | None = None
    kernel_modules: list[KernelModule] = field(default_factory=list)
    shared_libraries: list[SharedLibrary] = field(default_factory=list)
    gpl_binaries: list[GplBinary] = field(default_factory=list)
    license_files: list[LicenseFile] = field(default_factory=list)
    detected_licenses: list[DetectedLicense] = field(default_factory=list)
    library_versions: list[LibraryVersion] = field(default_factory=list)

    # Source metadata for each field
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    @staticmethod
    def _dataclass_to_dict(obj: Any, field_names: list[str]) -> dict[str, Any]:
        """Convert a dataclass instance to dict, filtering None values."""
        return {k: v for k in field_names if (v := getattr(obj, k)) is not None}

    def _convert_complex_field(self, key: str, value: Any) -> tuple[bool, Any]:
        """Convert complex fields to serializable format."""
        field_map: dict[str, list[str]] = {
            "kernel_modules": ["name", "path", "size"],
            "shared_libraries": ["name", "path", "size"],
            "gpl_binaries": ["name", "path", "license", "version"],
            "license_files": ["path", "content_preview"],
            "detected_licenses": ["component", "license", "detection_method"],
            "library_versions": ["name", "version", "soname"],
        }
        if key in field_map:
            return True, [self._dataclass_to_dict(item, field_map[key]) for item in value]
        return False, None


def parse_os_release(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Parse /etc/os-release file."""
    os_release = rootfs / "etc/os-release"
    if not os_release.exists():
        return

    try:
        content = os_release.read_text(encoding="utf-8", errors="replace")
        for line in content.splitlines():
            if line.startswith("NAME="):
                analysis.os_name = line.split("=", 1)[1].strip('"')
                analysis.add_metadata("os_name", "/etc/os-release", "NAME field")
            elif line.startswith("VERSION="):
                version_value = line.split("=", 1)[1].strip('"')
                analysis.os_version = version_value
                analysis.add_metadata("os_version", "/etc/os-release", "VERSION field")
            elif line.startswith("PRETTY_NAME="):
                analysis.os_pretty_name = line.split("=", 1)[1].strip('"')
                analysis.add_metadata("os_pretty_name", "/etc/os-release", "PRETTY_NAME field")
    except Exception as e:
        warn(f"Failed to parse /etc/os-release: {e}")

    # Set buildroot_version only when OS is actually Buildroot
    if analysis.os_name and analysis.os_name.lower() == "buildroot" and analysis.os_version:
        analysis.buildroot_version = analysis.os_version
        analysis.add_metadata(
            "buildroot_version",
            "/etc/os-release",
            "VERSION field (set only when NAME=Buildroot)",
        )


def extract_kernel_version(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Extract kernel version from module vermagic."""
    # Find first .ko file
    found_modules = find_files(rootfs, ["*.ko"], file_type="file", first_match_only=True)
    if not found_modules:
        warn("No kernel modules found to extract version")
        return

    ko_file = found_modules[0]

    try:
        # Run strings on the .ko file
        result = subprocess.run(
            ["strings", str(ko_file)],
            capture_output=True,
            text=True,
            check=False,
        )

        # Look for vermagic= string
        for line in result.stdout.splitlines():
            if "vermagic=" in line:
                analysis.kernel_version = line
                analysis.add_metadata(
                    "kernel_version",
                    "kernel module",
                    f"strings {ko_file.name} | grep vermagic",
                )
                # Extract just the vermagic value (after "vermagic=")
                vermagic_value = line.split("vermagic=", 1)[1]
                analysis.kernel_vermagic = vermagic_value
                analysis.add_metadata(
                    "kernel_vermagic",
                    "kernel module",
                    f"strings {ko_file.name} | grep vermagic | cut -d= -f2",
                )
                break
    except Exception as e:
        warn(f"Failed to extract kernel version: {e}")


def analyze_kernel_modules(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Analyze kernel modules (.ko files)."""
    found_modules = find_files(rootfs, ["*.ko"], file_type="file")

    modules = [
        KernelModule(
            name=path.name,
            path=get_relative_path(rootfs, path),
            size=get_file_size(path),
        )
        for path in found_modules
    ]

    analysis.kernel_modules = modules  # Already sorted by find_files
    analysis.kernel_modules_count = len(modules)
    analysis.add_metadata(
        "kernel_modules_count",
        "filesystem scan",
        "find rootfs -name '*.ko' | wc -l",
    )


def analyze_shared_libraries(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Analyze shared libraries (.so files)."""
    found_libraries = find_files(rootfs, ["*.so*"], file_type="file")

    libraries = [
        SharedLibrary(
            name=path.name,
            path=get_relative_path(rootfs, path),
            size=get_file_size(path),
        )
        for path in found_libraries
    ]

    # Already sorted by find_files, limit to first 100 for output
    analysis.shared_libraries = libraries[:100]
    analysis.shared_libraries_count = len(libraries)
    analysis.add_metadata(
        "shared_libraries_count",
        "filesystem scan",
        "find rootfs -name '*.so*' | wc -l",
    )


def analyze_busybox(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Analyze BusyBox binary."""
    busybox_path = rootfs / "bin/busybox"
    if not busybox_path.exists():
        return

    analysis.busybox_found = True
    analysis.add_metadata("busybox_found", "filesystem", "test -f /bin/busybox")

    try:
        # Extract version using strings
        result = subprocess.run(
            ["strings", str(busybox_path)],
            capture_output=True,
            text=True,
            check=False,
        )

        for line in result.stdout.splitlines():
            if "BusyBox v" in line:
                analysis.busybox_version = line
                analysis.add_metadata(
                    "busybox_version",
                    "/bin/busybox",
                    "strings /bin/busybox | grep 'BusyBox v'",
                )
                # Extract build date from parentheses (validate it looks like a date)
                date_match = re.search(r"\((\d{4}-\d{2}-\d{2}\s[^)]+)\)", line)
                if date_match:
                    analysis.busybox_build_date = date_match.group(1)
                    analysis.add_metadata(
                        "busybox_build_date",
                        "/bin/busybox",
                        "strings /bin/busybox | grep 'BusyBox v' | extract date from parens",
                    )
                break

        # Add to GPL binaries
        analysis.gpl_binaries.append(
            GplBinary(
                name="busybox",
                path="/bin/busybox",
                license="GPL-2.0",
                version=analysis.busybox_version,
            )
        )
    except Exception as e:
        warn(f"Failed to analyze BusyBox: {e}")


def analyze_gpl_binaries(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Identify GPL-licensed binaries."""
    # Known binaries and their standalone licenses (verified only when not a BusyBox symlink)
    gpl_binaries_map = {
        # GNU Coreutils (GPL-3.0+)
        "ls": "GPL-3.0+",
        "cp": "GPL-3.0+",
        "mv": "GPL-3.0+",
        "rm": "GPL-3.0+",
        "cat": "GPL-3.0+",
        "grep": "GPL-3.0+",
        "sed": "GPL-3.0+",
        "awk": "GPL-3.0+",
        # Shell interpreters
        "bash": "GPL-3.0+",
        "sh": "unknown (shell)",
        "ash": "GPL-2.0",
        "dash": "BSD-3-Clause",
        # Compression tools
        "tar": "GPL-3.0+",
        "gzip": "GPL-3.0+",
        "bzip2": "bzip2-1.0.6",
        "xz": "0BSD",
    }

    for binary_name, license_str in gpl_binaries_map.items():
        # Search for the binary in common locations
        search_paths = [
            rootfs / "bin",
            rootfs / "usr/bin",
            rootfs / "sbin",
            rootfs / "usr/sbin",
        ]
        for search_path in search_paths:
            if not search_path.exists():
                continue

            binary_path = search_path / binary_name
            is_symlink = binary_path.is_symlink()
            # Check is_symlink() explicitly: absolute symlinks in extracted rootfs
            # (e.g. /bin/sh -> /bin/busybox) appear dangling relative to the host OS.
            if is_symlink or (binary_path.exists() and binary_path.is_file()):
                path_relative = str(binary_path.relative_to(rootfs))

                # Only label as BusyBox if the symlink target actually points to busybox
                detected_license = license_str
                if is_symlink:
                    try:
                        target_name = binary_path.readlink().name.lower()
                    except OSError:
                        target_name = ""
                    if "busybox" in target_name:
                        detected_license = "BusyBox (GPL-2.0)"

                analysis.gpl_binaries.append(
                    GplBinary(
                        name=binary_name,
                        path=f"/{path_relative}",
                        license=detected_license,
                    )
                )
                break  # Found it, move to next binary


def analyze_license_files(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Find and analyze license files."""
    license_patterns = [
        "*license*",
        "*LICENSE*",
        "*copying*",
        "*COPYING*",
        "*copyright*",
        "*COPYRIGHT*",
    ]

    found_files = find_files(rootfs, license_patterns, file_type="file")

    license_files = []
    for license_file in found_files:
        # Skip very large files
        if get_file_size(license_file) > MAX_LICENSE_FILE_SIZE:
            continue

        try:
            content = license_file.read_text(encoding="utf-8", errors="replace")
            # Get first N lines
            lines = content.splitlines()[:MAX_LICENSE_PREVIEW_LINES]
            preview = "\n".join(lines)

            license_files.append(
                LicenseFile(
                    path=get_relative_path(rootfs, license_file),
                    content_preview=preview,
                )
            )

            # Limit total license files
            if len(license_files) >= MAX_LICENSE_FILES:
                break
        except Exception as e:
            warn(f"Failed to read license file {license_file}: {e}")

    analysis.license_files = license_files  # Already sorted by find_files


def detect_library_licenses(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Detect licenses from known library names."""
    # Known library -> license mapping
    known_licenses = {
        "libc.so": "LGPL-2.1",
        "libpthread": "LGPL-2.1",
        "libm.so": "LGPL-2.1",
        "libdl.so": "LGPL-2.1",
        "librt.so": "LGPL-2.1",
        "libstdc++": "GPL-3.0-with-GCC-exception",
        "libgcc": "GPL-3.0-with-GCC-exception",
        "libssl": "OpenSSL",
        "libcrypto": "OpenSSL",
        "libz.so": "Zlib",
        "libsqlite": "Public-Domain",
        "librockchip": "Apache-2.0",
        "librga": "Apache-2.0",
        "libavcodec": "LGPL-2.1",
        "libavformat": "LGPL-2.1",
        "libavutil": "LGPL-2.1",
    }

    detected = []
    for pattern, license_str in known_licenses.items():
        found_libs = find_files(
            rootfs,
            [f"*{pattern}*"],
            file_type="file",
            first_match_only=True,
        )
        # Filter for .so files
        found_so_libs = [lib for lib in found_libs if ".so" in lib.name]
        if found_so_libs:
            detected.append(
                DetectedLicense(
                    component=pattern,
                    license=license_str,
                    detection_method="Known library name matching",
                )
            )

    analysis.detected_licenses = detected  # Already sorted by dict iteration order


def extract_library_versions(rootfs: Path, analysis: RootfsAnalysis) -> None:
    """Extract version strings from shared libraries using strings command.

    Iterates LIBRARY_PATTERNS, finds matching .so files, runs strings on them,
    and extracts version numbers using regex patterns.

    Args:
        rootfs: Root filesystem path
        analysis: RootfsAnalysis to populate
    """
    versions: list[LibraryVersion] = []

    for name, glob_pattern, regex_pattern in LIBRARY_PATTERNS:
        matches = find_files(rootfs, [glob_pattern], file_type="file")
        if not matches:
            continue

        lib_path = matches[0]
        soname = lib_path.name
        version: str | None = None

        if regex_pattern is not None:
            try:
                result = subprocess.run(
                    ["strings", str(lib_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                for line in result.stdout.splitlines():
                    match = re.search(regex_pattern, line)
                    if match:
                        version = match.group(1)
                        break
            except (OSError, subprocess.SubprocessError):
                warn(f"Failed to extract version for {name}")

        versions.append(LibraryVersion(name=name, version=version, soname=soname))

    analysis.library_versions = versions
    if versions:
        analysis.add_metadata(
            "library_versions",
            "shared libraries",
            "strings <lib> | grep <version_pattern>",
        )


def analyze_rootfs(firmware_path: str, rootfs: Path) -> RootfsAnalysis:
    """Analyze root filesystem and return structured results."""
    firmware = Path(firmware_path)

    # Create analysis object
    analysis = RootfsAnalysis(
        firmware_file=firmware.name,
        rootfs_path=str(rootfs),
    )

    analysis.add_metadata("firmware_file", "filesystem", "basename(firmware_path)")
    analysis.add_metadata("rootfs_path", "binwalk extraction", "find_squashfs_rootfs()")

    # Perform analyses
    section("Build Information")
    parse_os_release(rootfs, analysis)

    section("Kernel Version")
    extract_kernel_version(rootfs, analysis)

    section("Kernel Modules")
    analyze_kernel_modules(rootfs, analysis)

    section("Shared Libraries")
    analyze_shared_libraries(rootfs, analysis)

    section("Library Versions")
    extract_library_versions(rootfs, analysis)

    section("GPL Binaries")
    analyze_busybox(rootfs, analysis)
    analyze_gpl_binaries(rootfs, analysis)

    section("License Files")
    analyze_license_files(rootfs, analysis)

    section("License Detection")
    detect_library_licenses(rootfs, analysis)

    return analysis


# Field order for TOML output
SIMPLE_FIELDS = [
    "firmware_file",
    "rootfs_path",
    "os_name",
    "os_version",
    "os_pretty_name",
    "buildroot_version",
    "kernel_version",
    "kernel_vermagic",
    "kernel_modules_count",
    "shared_libraries_count",
    "busybox_found",
    "busybox_version",
    "busybox_build_date",
]

COMPLEX_FIELDS = [
    "kernel_modules",
    "shared_libraries",
    "library_versions",
    "gpl_binaries",
    "license_files",
    "detected_licenses",
]


class RootfsScript(AnalysisScript):
    """Root filesystem analysis script."""

    def __init__(self) -> None:
        """Initialize rootfs analysis script."""
        super().__init__(
            description="Analyze root filesystem contents",
            title="Root filesystem analysis",
            simple_fields=SIMPLE_FIELDS,
            complex_fields=COMPLEX_FIELDS,
        )

    def analyze(self, firmware_path: str) -> AnalysisBase:
        """Run rootfs analysis on firmware.

        Args:
            firmware_path: Path to firmware file

        Returns:
            RootfsAnalysis results
        """
        # Extract firmware and find rootfs
        _, rootfs = self.initialize_extraction(firmware_path)
        return analyze_rootfs(firmware_path, rootfs)


if __name__ == "__main__":
    RootfsScript().run()
