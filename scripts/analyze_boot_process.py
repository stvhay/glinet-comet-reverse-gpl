#!/usr/bin/env python3
"""Analyze boot process and partition layout.

Usage: ./scripts/analyze_boot_process.py [firmware.img] [--format FORMAT]

Outputs: TOML (default) or JSON to stdout with source metadata
         Also generates boot-process.md for backward compatibility

This script documents:
- Boot chain (BROM -> SPL -> OP-TEE -> U-Boot -> Kernel)
- Partition layout
- FIT image structure
- A/B slot configuration

Arguments:
    firmware.img      Path to firmware file (optional, downloads default if not provided)
    --format FORMAT   Output format: 'toml' (default) or 'json'
"""

import re
import struct
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.base_script import AnalysisScript
from lib.finders import find_elf_binaries, find_files
from lib.logging import error, section, success, warn
from lib.offsets import OffsetManager

# A/B redundancy detection threshold
MIN_FIT_IMAGES_FOR_AB = 2

# FIT info extraction limit
FIT_INFO_LINE_LIMIT = 30

# Rockchip parameter file constants
RKFW_PARAM_OFFSET_POS = 0x22
RKFW_PARAM_MAX_SIZE = 65536


@dataclass(frozen=True, slots=True)
class ComponentVersion:
    """Version information for a boot component."""

    component: str
    version: str
    source: str


@dataclass(frozen=True, slots=True)
class HardwareProperty:
    """Hardware platform property."""

    property: str
    value: str
    source: str


@dataclass(frozen=True, slots=True)
class BootComponent:
    """Boot chain component detection."""

    stage: str
    found: bool
    evidence: str


@dataclass(frozen=True, slots=True)
class Partition:
    """Partition/region information."""

    region: str
    offset: str
    size_mb: int
    type: str
    content: str


@dataclass(frozen=True, slots=True)
class ConsoleConfig:
    """Console configuration."""

    parameter: str
    value: str
    source: str


@dataclass(slots=True)
class BootProcessAnalysis(AnalysisBase):
    """Results of boot process analysis."""

    firmware_file: str
    firmware_size: int
    soc_name: str | None = None
    cpu_architecture: str | None = None
    storage_type: str | None = None
    console_device: str | None = None
    console_baudrate: str | None = None
    hardware_properties: list[HardwareProperty] = field(default_factory=list)
    boot_components: list[BootComponent] = field(default_factory=list)
    component_versions: list[ComponentVersion] = field(default_factory=list)
    partitions: list[Partition] = field(default_factory=list)
    bootloader_fit_info: str | None = None
    kernel_fit_info: str | None = None
    ab_redundancy: bool = False
    ab_evidence: str | None = None
    kernel_cmdline: str | None = None
    console_configs: list[ConsoleConfig] = field(default_factory=list)

    # Source metadata for each field
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def _convert_complex_field(self, key: str, value: Any) -> tuple[bool, Any]:
        """Convert complex fields to serializable format."""
        if key == "hardware_properties":
            return True, [
                {"property": p.property, "value": p.value, "source": p.source} for p in value
            ]
        if key == "boot_components":
            return True, [
                {"stage": c.stage, "found": c.found, "evidence": c.evidence} for c in value
            ]
        if key == "component_versions":
            return True, [
                {"component": v.component, "version": v.version, "source": v.source} for v in value
            ]
        if key == "partitions":
            return True, [
                {
                    "region": p.region,
                    "offset": p.offset,
                    "size_mb": p.size_mb,
                    "type": p.type,
                    "content": p.content,
                }
                for p in value
            ]
        if key == "console_configs":
            return True, [
                {"parameter": c.parameter, "value": c.value, "source": c.source} for c in value
            ]
        return False, None


def find_rootfs(extract_dir: Path) -> Path | None:
    """Find SquashFS rootfs in extractions."""
    # Look for squashfs-root directory
    found_dirs = find_files(extract_dir, ["squashfs-root"], file_type="dir", first_match_only=True)
    return found_dirs[0] if found_dirs else None


def get_fit_info(dts_file: Path) -> str | None:
    """Extract FIT information from DTS file."""
    if dts_file.exists():
        try:
            return dts_file.read_text()
        except (OSError, UnicodeDecodeError) as e:
            warn(f"Failed to read DTS file {dts_file}: {e}")
            return None
    return None


@cache
def load_firmware_offsets(output_dir: Path) -> dict[str, str | int]:
    """Load firmware offsets from binwalk analysis artifact."""
    manager = OffsetManager(output_dir)
    try:
        manager.load_from_shell_script()
        return manager.offsets
    except FileNotFoundError as e:
        error(f"Firmware offsets not found: {e}")
        error("Run analyze_binwalk.py first to generate offset artifacts")
        sys.exit(1)


def extract_rockchip_parameter(firmware_path: Path) -> str | None:
    """Extract the Rockchip parameter file from RKFW firmware image.

    The RKFW format embeds a parameter file at an offset specified in the
    firmware header. The parameter file contains partition layout definitions
    in CMDLINE format.

    Args:
        firmware_path: Path to firmware image

    Returns:
        Parameter file contents as string, or None if extraction fails
    """
    try:
        with firmware_path.open("rb") as f:
            # Read RKFW magic
            magic = f.read(4)
            if magic != b"RKFW":
                return None

            # Read parameter offset from header (little-endian uint32 at 0x22)
            f.seek(RKFW_PARAM_OFFSET_POS)
            param_offset = struct.unpack("<I", f.read(4))[0]

            # Read parameter section header (4 bytes magic + 4 bytes size)
            f.seek(param_offset)
            param_magic = f.read(4)
            if param_magic != b"PARM":
                return None

            param_size = struct.unpack("<I", f.read(4))[0]
            if param_size > RKFW_PARAM_MAX_SIZE:
                # Sanity check: parameter files are typically < 1KB
                return None

            # Read parameter content
            param_data = f.read(param_size)
            return param_data.decode("utf-8", errors="replace")
    except (OSError, struct.error, ValueError) as e:
        warn(f"Failed to extract Rockchip parameter file: {e}")
        return None


def parse_rockchip_partitions(param_content: str) -> list[Partition]:
    """Parse partition definitions from Rockchip parameter file content.

    The parameter file uses CMDLINE format with mtdparts/blkdevparts syntax:
    CMDLINE:mtdparts=rk29xxnand:0x2000@0x2000(uboot),...

    Args:
        param_content: Raw parameter file text

    Returns:
        List of Partition objects parsed from parameter file
    """
    partitions: list[Partition] = []

    # Find CMDLINE line containing partition definitions
    for raw_line in param_content.splitlines():
        line = raw_line.strip()
        if not line.startswith("CMDLINE:"):
            continue

        # Extract mtdparts or blkdevparts definition
        parts_match = re.search(r"(?:mtdparts|blkdevparts)=[^:]+:(.*?)(?:\s|$)", line)
        if not parts_match:
            continue

        parts_str = parts_match.group(1)
        # Parse each partition: size@offset(name)
        for part_match in re.finditer(r"(0x[0-9a-fA-F]+|-)@(0x[0-9a-fA-F]+)\(([^)]+)\)", parts_str):
            size_str = part_match.group(1)
            offset_str = part_match.group(2)

            # Convert size from 512-byte sectors to MB
            if size_str == "-":
                size_mb = 0  # Remaining space
            else:
                size_sectors = int(size_str, 16)
                size_mb = (size_sectors * 512) // (1024 * 1024)

            name = part_match.group(3)

            # Determine partition type and content from name
            ptype, content = _classify_partition(name)

            partitions.append(
                Partition(
                    region=name,
                    offset=offset_str,
                    size_mb=size_mb,
                    type=ptype,
                    content=content,
                )
            )

    return partitions


def _classify_partition(name: str) -> tuple[str, str]:
    """Classify a partition by name into type and content description.

    Args:
        name: Partition name from parameter file

    Returns:
        Tuple of (type, content description)
    """
    classifications: dict[str, tuple[str, str]] = {
        "uboot": ("raw", "U-Boot bootloader"),
        "trust": ("raw", "OP-TEE / Trusted firmware"),
        "misc": ("raw", "Boot control / recovery flags"),
        "dtb": ("raw", "Device tree blob"),
        "dtbo": ("raw", "Device tree overlay"),
        "boot": ("FIT/raw", "Kernel + ramdisk"),
        "recovery": ("FIT/raw", "Recovery kernel + ramdisk"),
        "rootfs": ("SquashFS", "Main filesystem"),
        "oem": ("ext4", "OEM data partition"),
        "userdata": ("ext4", "User data partition"),
        "reserved": ("raw", "Reserved space"),
    }

    # Try exact match first
    if name in classifications:
        return classifications[name]

    # Try prefix match (e.g., dtb1, dtb2)
    for prefix, (ptype, content) in classifications.items():
        if name.startswith(prefix):
            return ptype, content

    return "unknown", name


def analyze_storage_type(analysis: BootProcessAnalysis, dts_file: Path | None) -> None:
    """Determine storage type from bootargs or device tree.

    Looks for eMMC/SD card evidence in kernel command line (root=/dev/mmcblk)
    or DTS mmc/emmc/dwmmc nodes.

    Args:
        analysis: Analysis object to update
        dts_file: Path to device tree source file (may be None)
    """
    # Check kernel command line for mmcblk references
    if analysis.kernel_cmdline and "mmcblk" in analysis.kernel_cmdline:
        analysis.storage_type = "eMMC"
        analysis.add_metadata(
            "storage_type",
            "kernel-cmdline",
            "bootargs contains mmcblk reference indicating eMMC/MMC storage",
        )
        return

    # Check DTS for eMMC/MMC controller nodes
    if dts_file and dts_file.exists():
        try:
            content = dts_file.read_text()
            if re.search(r"(?:emmc|mmc-hs[24]00|sdhci)", content, re.IGNORECASE):
                analysis.storage_type = "eMMC"
                analysis.add_metadata(
                    "storage_type",
                    "device-tree",
                    "DTS contains eMMC/SDHCI controller nodes",
                )
                return
        except (OSError, ValueError):
            pass

    # Check U-Boot environment for mmc references
    if analysis.kernel_cmdline and "mmc" in analysis.kernel_cmdline.lower():
        analysis.storage_type = "eMMC"
        analysis.add_metadata(
            "storage_type",
            "kernel-cmdline",
            "bootargs contains mmc reference",
        )


def _analyze_partitions_from_firmware(
    firmware: Path, offsets: dict[str, str | int], analysis: BootProcessAnalysis
) -> None:
    """Try Rockchip parameter file first, fall back to offset-based partitions."""
    param_content = extract_rockchip_parameter(firmware)
    if param_content:
        param_partitions = parse_rockchip_partitions(param_content)
        if param_partitions:
            analysis.partitions.extend(param_partitions)
            analysis.add_metadata(
                "partitions",
                "rockchip-parameter-file",
                "parse CMDLINE mtdparts from RKFW parameter section",
            )
    if not analysis.partitions:
        analyze_partitions(offsets, analysis)


def analyze_boot_process(
    firmware_path: str, extract_dir: Path, offsets: dict[str, str | int]
) -> BootProcessAnalysis:
    """Analyze boot process and partition layout.

    Args:
        firmware_path: Path to firmware file
        extract_dir: Extraction directory
        offsets: Firmware offsets from binwalk analysis

    Returns:
        BootProcessAnalysis object with findings
    """
    firmware = Path(firmware_path)

    section("Analyzing boot chain")

    # Create analysis object
    analysis = BootProcessAnalysis(
        firmware_file=firmware.name,
        firmware_size=firmware.stat().st_size,
    )

    analysis.add_metadata("firmware_file", "filesystem", "Path(firmware).name")
    analysis.add_metadata("firmware_size", "filesystem", "Path(firmware).stat().st_size")

    # Convert hex offsets to directory names (binwalk uses uppercase hex without 0x prefix)
    bootloader_offset_dec = offsets.get("BOOTLOADER_FIT_OFFSET_DEC")
    kernel_offset_dec = offsets.get("KERNEL_FIT_OFFSET_DEC")

    if bootloader_offset_dec and isinstance(bootloader_offset_dec, int):
        bootloader_dir = f"{bootloader_offset_dec:X}"
    else:
        bootloader_dir = None

    if kernel_offset_dec and isinstance(kernel_offset_dec, int):
        kernel_dir = f"{kernel_offset_dec:X}"
    else:
        kernel_dir = None

    # Get DTS files if available (supporting both direct and binwalk-nested paths)
    def _find_offset_dtb(offset_dir: str | None) -> Path | None:
        if not offset_dir:
            return None
        direct = extract_dir / offset_dir / "system.dtb"
        if direct.exists():
            return direct
        nested = sorted(extract_dir.rglob(f"{offset_dir}/system.dtb"))
        return nested[0] if nested else None

    bootloader_dts = _find_offset_dtb(bootloader_dir)
    kernel_dts = _find_offset_dtb(kernel_dir)

    # Extract FIT information
    if bootloader_dts:
        analysis.bootloader_fit_info = get_fit_info(bootloader_dts)
        if analysis.bootloader_fit_info:
            analysis.add_metadata(
                "bootloader_fit_info",
                "device-tree",
                f"read {bootloader_dts.relative_to(extract_dir)}",
            )

    if kernel_dts:
        analysis.kernel_fit_info = get_fit_info(kernel_dts)
        if analysis.kernel_fit_info:
            analysis.add_metadata(
                "kernel_fit_info", "device-tree", f"read {kernel_dts.relative_to(extract_dir)}"
            )

    # Analyze hardware properties
    kernel_full_dts = find_largest_dts(extract_dir)
    if kernel_full_dts:
        analyze_hardware_properties(kernel_full_dts, analysis, extract_dir)

    # Analyze boot components
    analyze_boot_components(firmware, extract_dir, offsets, analysis)

    # Analyze component versions
    analyze_component_versions(firmware, extract_dir, analysis)

    # Analyze partition layout (try Rockchip parameter file first, fall back to offsets)
    _analyze_partitions_from_firmware(firmware, offsets, analysis)

    # Analyze A/B redundancy
    analyze_ab_redundancy(extract_dir, analysis)

    # Analyze boot configuration and storage type
    if kernel_full_dts:
        analyze_boot_config(kernel_full_dts, analysis)
    analyze_storage_type(analysis, kernel_full_dts)

    return analysis


def find_largest_dts(extract_dir: Path) -> Path | None:
    """Find the largest DTS file which contains full device tree."""
    dts_files = find_files(extract_dir, ["system.dtb"], file_type="file")
    if not dts_files:
        return None

    # Return largest file
    return max(dts_files, key=lambda p: p.stat().st_size)


def analyze_hardware_properties(
    dts_file: Path, analysis: BootProcessAnalysis, extract_dir: Path
) -> None:
    """Extract hardware platform properties from device tree."""
    try:
        content = dts_file.read_text()

        # Extract compatible string
        if match := re.search(r'compatible = "([^"]+)"', content):
            compat = match.group(1)
            analysis.hardware_properties.append(
                HardwareProperty(
                    property="Device Tree Compatible", value=f"`{compat}`", source="DTS"
                )
            )

            # Derive SoC from compatible string
            if "rv1126" in compat:
                soc_value = "Rockchip RV1126"
                analysis.hardware_properties.append(
                    HardwareProperty(property="SoC", value=soc_value, source="DTS compatible")
                )
                analysis.soc_name = soc_value
                analysis.add_metadata(
                    "soc_name",
                    "device-tree",
                    "derived from DTS compatible string containing rv1126",
                )

        # Derive architecture from ELF binaries in rootfs
        rootfs = find_rootfs(extract_dir)
        if rootfs:
            elf_candidates = find_elf_binaries(rootfs, ["busybox", "sh", "ls", "cat"])
            for elf_sample in elf_candidates:
                try:
                    result = subprocess.run(
                        ["file", str(elf_sample)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if arch_match := re.search(r"(ARM|x86-64|aarch64)", result.stdout):
                        arch = arch_match.group(1)
                        analysis.hardware_properties.append(
                            HardwareProperty(
                                property="Architecture", value=arch, source="ELF header"
                            )
                        )
                        # Derive CPU architecture from ELF arch and DTS CPU compatible string
                        if arch == "ARM":
                            cortex_match = re.search(
                                r'compatible\s*=\s*"arm,(cortex-[a-z0-9]+)"',
                                content,
                                re.IGNORECASE,
                            )
                            if cortex_match:
                                core_id = cortex_match.group(1).split("-", 1)[1].upper()
                                cpu_arch = f"ARM Cortex-{core_id} (32-bit)"
                            else:
                                cpu_arch = "ARM (32-bit)"
                        elif arch == "aarch64":
                            cpu_arch = "ARM (64-bit)"
                        else:
                            cpu_arch = arch
                        analysis.cpu_architecture = cpu_arch
                        analysis.add_metadata(
                            "cpu_architecture",
                            "ELF-header",
                            f"file command on {elf_sample.name} reports {arch}",
                        )
                        break
                except (OSError, subprocess.SubprocessError):
                    continue
    except (OSError, ValueError) as e:
        warn(f"Failed to analyze hardware properties: {e}")


def analyze_boot_components(
    firmware: Path,
    extract_dir: Path,
    offsets: dict[str, str | int],
    analysis: BootProcessAnalysis,
) -> None:
    """Analyze boot chain components."""
    # Check for OP-TEE
    tee_files = find_files(extract_dir, ["tee.bin"], file_type="file", first_match_only=True)
    tee_found = len(tee_files) > 0
    analysis.boot_components.append(
        BootComponent(
            stage="OP-TEE",
            found=tee_found,
            evidence="tee.bin found in extraction" if tee_found else "tee.bin not found",
        )
    )

    # Check for U-Boot
    uboot_files = find_files(extract_dir, ["u-boot*"], file_type="file")
    if uboot_files:
        analysis.boot_components.append(
            BootComponent(
                stage="U-Boot",
                found=True,
                evidence="u-boot binary found in extraction",
            )
        )
    else:
        # Check firmware strings
        try:
            result = subprocess.run(
                ["strings", str(firmware)],
                capture_output=True,
                text=True,
                check=False,
            )
            uboot_in_strings = "U-Boot" in result.stdout
            analysis.boot_components.append(
                BootComponent(
                    stage="U-Boot",
                    found=uboot_in_strings,
                    evidence=(
                        "U-Boot strings found in firmware"
                        if uboot_in_strings
                        else "U-Boot not identified"
                    ),
                )
            )
        except (OSError, subprocess.SubprocessError) as e:
            warn(f"Failed to run strings on firmware: {e}")
            analysis.boot_components.append(
                BootComponent(stage="U-Boot", found=False, evidence="U-Boot not identified")
            )

    # Check for kernel FIT
    kernel_fit_offset = offsets.get("KERNEL_FIT_OFFSET")
    if kernel_fit_offset:
        analysis.boot_components.append(
            BootComponent(
                stage="Kernel",
                found=True,
                evidence=f"FIT image at offset `{kernel_fit_offset}`",
            )
        )
    else:
        analysis.boot_components.append(
            BootComponent(stage="Kernel", found=False, evidence="Kernel FIT not identified")
        )

    # Check for initramfs/CPIO
    rootfs_cpio_offset = offsets.get("ROOTFS_CPIO_OFFSET")
    if rootfs_cpio_offset:
        analysis.boot_components.append(
            BootComponent(
                stage="Initramfs",
                found=True,
                evidence=f"CPIO at offset `{rootfs_cpio_offset}`",
            )
        )
    else:
        analysis.boot_components.append(
            BootComponent(stage="Initramfs", found=False, evidence="CPIO not identified")
        )

    # Check for SquashFS
    squashfs_offset = offsets.get("SQUASHFS_OFFSET")
    if squashfs_offset:
        analysis.boot_components.append(
            BootComponent(
                stage="SquashFS",
                found=True,
                evidence=f"Filesystem at offset `{squashfs_offset}`",
            )
        )
    else:
        analysis.boot_components.append(
            BootComponent(stage="SquashFS", found=False, evidence="SquashFS not identified")
        )


def analyze_component_versions(
    firmware: Path, extract_dir: Path, analysis: BootProcessAnalysis
) -> None:
    """Extract component versions."""
    # Extract U-Boot version
    try:
        result = subprocess.run(
            ["strings", str(firmware)],
            capture_output=True,
            text=True,
            check=False,
        )
        if match := re.search(r"U-Boot [0-9]+\.[0-9]+(?:\.[0-9]+)?", result.stdout):
            uboot_version = match.group(0)
        else:
            uboot_version = "unknown"
    except (OSError, subprocess.SubprocessError) as e:
        warn(f"Failed to extract U-Boot version: {e}")
        uboot_version = "unknown"

    analysis.component_versions.append(
        ComponentVersion(component="U-Boot", version=uboot_version, source="Binary strings")
    )

    # Extract kernel version from modules
    rootfs = find_rootfs(extract_dir)
    kernel_version = "unknown"
    if rootfs:
        ko_files = find_files(rootfs, ["*.ko"], file_type="file")
        for ko_file in ko_files:
            try:
                result = subprocess.run(
                    ["strings", str(ko_file)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if match := re.search(r"vermagic=([0-9]+\.[0-9]+\.[0-9]+)", result.stdout):
                    kernel_version = match.group(1)
                    break
            except (OSError, subprocess.SubprocessError):
                continue

    analysis.component_versions.append(
        ComponentVersion(component="Linux Kernel", version=kernel_version, source="Module vermagic")
    )

    # Get Buildroot version if available
    if rootfs:
        os_release = rootfs / "etc" / "os-release"
        if os_release.exists():
            try:
                content = os_release.read_text()
                if match := re.search(r'^VERSION="?([^"\n]+)"?', content, re.MULTILINE):
                    br_version = match.group(1)
                    analysis.component_versions.append(
                        ComponentVersion(
                            component="Buildroot", version=br_version, source="/etc/os-release"
                        )
                    )
            except OSError as e:
                warn(f"Failed to read {os_release}: {e}")


def analyze_partitions(offsets: dict[str, str | int], analysis: BootProcessAnalysis) -> None:
    """Analyze partition layout from offsets."""
    bootloader_fit_offset = offsets.get("BOOTLOADER_FIT_OFFSET")
    bootloader_fit_offset_dec = offsets.get("BOOTLOADER_FIT_OFFSET_DEC")
    kernel_fit_offset = offsets.get("KERNEL_FIT_OFFSET")
    kernel_fit_offset_dec = offsets.get("KERNEL_FIT_OFFSET_DEC")
    rootfs_cpio_offset = offsets.get("ROOTFS_CPIO_OFFSET")
    rootfs_cpio_offset_dec = offsets.get("ROOTFS_CPIO_OFFSET_DEC")
    squashfs_offset = offsets.get("SQUASHFS_OFFSET")
    squashfs_offset_dec = offsets.get("SQUASHFS_OFFSET_DEC")
    squashfs_size = offsets.get("SQUASHFS_SIZE")

    # Calculate sizes from offsets
    if (
        bootloader_fit_offset
        and bootloader_fit_offset_dec
        and kernel_fit_offset_dec
        and isinstance(bootloader_fit_offset_dec, int)
        and isinstance(kernel_fit_offset_dec, int)
    ):
        bl_size = (kernel_fit_offset_dec - bootloader_fit_offset_dec) // 1024 // 1024
        analysis.partitions.append(
            Partition(
                region="Bootloader",
                offset=str(bootloader_fit_offset),
                size_mb=bl_size,
                type="FIT",
                content="U-Boot + OP-TEE",
            )
        )

    if (
        kernel_fit_offset
        and kernel_fit_offset_dec
        and rootfs_cpio_offset_dec
        and isinstance(kernel_fit_offset_dec, int)
        and isinstance(rootfs_cpio_offset_dec, int)
    ):
        kernel_size = (rootfs_cpio_offset_dec - kernel_fit_offset_dec) // 1024 // 1024
        analysis.partitions.append(
            Partition(
                region="Kernel",
                offset=str(kernel_fit_offset),
                size_mb=kernel_size,
                type="FIT",
                content="Linux kernel + DTB",
            )
        )

    if (
        rootfs_cpio_offset
        and rootfs_cpio_offset_dec
        and squashfs_offset_dec
        and isinstance(rootfs_cpio_offset_dec, int)
        and isinstance(squashfs_offset_dec, int)
    ):
        cpio_size = (squashfs_offset_dec - rootfs_cpio_offset_dec) // 1024 // 1024
        analysis.partitions.append(
            Partition(
                region="Initramfs",
                offset=str(rootfs_cpio_offset),
                size_mb=cpio_size,
                type="CPIO",
                content="Early userspace",
            )
        )

    if squashfs_offset and squashfs_size and isinstance(squashfs_size, int):
        sq_size = squashfs_size // 1024 // 1024
        analysis.partitions.append(
            Partition(
                region="Root FS",
                offset=str(squashfs_offset),
                size_mb=sq_size,
                type="SquashFS",
                content="Main filesystem",
            )
        )


def analyze_ab_redundancy(extract_dir: Path, analysis: BootProcessAnalysis) -> None:
    """Analyze A/B partition scheme."""
    bootloader_fits = len(find_files(extract_dir, ["system.dtb"], file_type="file"))

    if bootloader_fits > MIN_FIT_IMAGES_FOR_AB:
        analysis.ab_redundancy = True
        analysis.ab_evidence = (
            f"Found {bootloader_fits} FIT image DTBs in extraction. "
            "Multiple bootloader/kernel slots suggests A/B OTA support."
        )
        analysis.add_metadata(
            "ab_redundancy",
            "binwalk-extraction",
            f"count system.dtb files: {bootloader_fits} > 2",
        )
    else:
        analysis.ab_redundancy = False


def analyze_boot_config(dts_file: Path, analysis: BootProcessAnalysis) -> None:
    """Extract boot configuration from device tree."""
    try:
        content = dts_file.read_text()

        # Extract kernel command line
        if match := re.search(r'bootargs = "([^"]+)"', content):
            analysis.kernel_cmdline = match.group(1)
            analysis.add_metadata(
                "kernel_cmdline", "device-tree", "extract bootargs property from DTS"
            )

        # Extract UART/console settings (DTS cells may be hex like <0x16e360> or decimal)
        baudrate = None
        if match := re.search(r"rockchip,baudrate = <([^>]+)>", content):
            baudrate = int(match.group(1).strip(), 0)

        # Try to extract console from stdout-path or bootargs
        console_match = re.search(r'stdout-path = "([^"]+)"', content)
        if not console_match and analysis.kernel_cmdline:
            console_match = re.search(r"console=([^ ]+)", analysis.kernel_cmdline)
        console = console_match.group(1) if console_match else None

        if baudrate:
            analysis.console_configs.append(
                ConsoleConfig(
                    parameter="Baud Rate", value=str(baudrate), source="DTS rockchip,baudrate"
                )
            )
            analysis.console_baudrate = str(baudrate)
            analysis.add_metadata(
                "console_baudrate",
                "device-tree",
                "rockchip,baudrate property in DTS",
            )

        if console:
            analysis.console_configs.append(
                ConsoleConfig(parameter="Console", value=console, source="DTS stdout-path/bootargs")
            )
            # Extract just the device name (e.g., "ttyFIQ0" from "ttyFIQ0,1500000n8"
            # or "serial0" from "serial0:1500000n8")
            console_dev = re.split(r"[,:]", console)[0]
            analysis.console_device = console_dev
            analysis.add_metadata(
                "console_device",
                "device-tree",
                "stdout-path or bootargs console= in DTS",
            )

    except (OSError, ValueError) as e:
        warn(f"Failed to analyze boot config: {e}")


def _write_hardware_table(f: Any, hardware_properties: list[HardwareProperty]) -> None:
    """Write hardware platform table to markdown."""
    f.write("## Hardware Platform\n")
    f.write("\n")
    f.write("| Property | Value | Source |\n")
    f.write("|----------|-------|--------|\n")
    for prop in hardware_properties:
        f.write(f"| {prop.property} | {prop.value} | {prop.source} |\n")
    f.write("\n")


def _write_partitions_table(f: Any, partitions: list[Partition]) -> None:
    """Write partition layout table to markdown."""
    f.write("## Partition Layout\n")
    f.write("\n")
    f.write("Derived from firmware offsets in `binwalk-offsets.sh`:\n")
    f.write("\n")
    f.write("| Region | Offset | Size | Type | Content |\n")
    f.write("|--------|--------|------|------|--------|\n")
    for partition in partitions:
        f.write(
            f"| {partition.region} | `{partition.offset}` | ~{partition.size_mb} MB | "
            f"{partition.type} | {partition.content} |\n"
        )
    f.write("\n")
    f.write("*Note: Sizes calculated from offset differences. ")
    f.write("Actual partition table may differ.*\n")
    f.write("\n")


def _write_fit_section(f: Any, title: str, fit_info: str | None) -> None:
    """Write a FIT image section to markdown."""
    if fit_info:
        f.write(f"### {title}\n")
        f.write("\n")
        f.write("```\n")
        if "configurations" in fit_info:
            lines = fit_info.split("\n")
            in_config = False
            line_count = 0
            for line in lines:
                if "configurations" in line:
                    in_config = True
                if in_config:
                    f.write(line + "\n")
                    line_count += 1
                    if line_count >= FIT_INFO_LINE_LIMIT:
                        break
        else:
            f.write("Could not parse\n")
        f.write("```\n")
    else:
        f.write(f"*{title} DTS not available*\n")
    f.write("\n")


def _write_boot_config(
    f: Any, kernel_cmdline: str | None, console_configs: list[ConsoleConfig]
) -> None:
    """Write boot configuration section to markdown."""
    f.write("## Boot Configuration\n")
    f.write("\n")

    if kernel_cmdline:
        f.write("### Kernel Command Line\n")
        f.write("\n")
        f.write("```\n")
        f.write(kernel_cmdline)
        f.write("\n```\n")
        f.write("\n")

    if console_configs:
        f.write("### Console Configuration\n")
        f.write("\n")
        f.write("| Parameter | Value | Source |\n")
        f.write("|-----------|-------|--------|\n")
        for config in console_configs:
            f.write(f"| {config.parameter} | {config.value} | {config.source} |\n")
        f.write("\n")


def generate_markdown(analysis: BootProcessAnalysis, output_file: Path) -> None:
    """Generate markdown report for backward compatibility."""
    timestamp = datetime.now(UTC).isoformat()

    with output_file.open("w") as f:
        # Header
        f.write("# Boot Process and Partition Layout\n")
        f.write("\n")
        f.write("**GL.iNet Comet (GL-RM1) Firmware**\n")
        f.write("\n")
        f.write(f"Generated: {timestamp}\n")
        f.write("\n")
        f.write("Analysis of the GL.iNet Comet boot chain and storage layout.\n")
        f.write("\n")

        # Hardware Platform
        if analysis.hardware_properties:
            _write_hardware_table(f, analysis.hardware_properties)

        # Boot Chain
        f.write("## Boot Chain\n")
        f.write("\n")
        f.write("See [docs/reference/rockchip-boot-chain.md](")
        f.write("../docs/reference/rockchip-boot-chain.md)\n")
        f.write("for the standard Rockchip RV1126 boot sequence.\n")
        f.write("\n")
        f.write("Components found in this firmware:\n")
        f.write("\n")
        f.write("| Stage | Found | Evidence |\n")
        f.write("|-------|-------|----------|\n")
        for component in analysis.boot_components:
            found_icon = "✅" if component.found else "❓"
            f.write(f"| {component.stage} | {found_icon} | {component.evidence} |\n")
        f.write("\n")

        # Component Versions
        if analysis.component_versions:
            f.write("## Component Versions\n")
            f.write("\n")
            f.write("| Component | Version | Source |\n")
            f.write("|-----------|---------|--------|\n")
            for version in analysis.component_versions:
                f.write(f"| {version.component} | {version.version} | {version.source} |\n")
            f.write("\n")

        # Partition Layout
        if analysis.partitions:
            _write_partitions_table(f, analysis.partitions)

        # FIT Image Structure
        f.write("## FIT Image Structure\n")
        f.write("\n")

        _write_fit_section(f, "Bootloader FIT", analysis.bootloader_fit_info)
        _write_fit_section(f, "Kernel FIT", analysis.kernel_fit_info)

        # A/B Partition Scheme
        f.write("## A/B Partition Scheme\n")
        f.write("\n")
        if analysis.ab_redundancy and analysis.ab_evidence:
            f.write("**Evidence of A/B redundancy:**\n")
            f.write("\n")
            f.write(f"- {analysis.ab_evidence}\n")
        else:
            f.write("*No clear evidence of A/B partition scheme found.*\n")
        f.write("\n")

        # Boot Configuration
        _write_boot_config(f, analysis.kernel_cmdline, analysis.console_configs)

    success("Wrote boot-process.md")


# Field order for TOML output
SIMPLE_FIELDS = [
    "firmware_file",
    "firmware_size",
    "soc_name",
    "cpu_architecture",
    "storage_type",
    "console_device",
    "console_baudrate",
    "bootloader_fit_info",
    "kernel_fit_info",
    "ab_redundancy",
    "ab_evidence",
    "kernel_cmdline",
]

COMPLEX_FIELDS = [
    "hardware_properties",
    "boot_components",
    "component_versions",
    "partitions",
    "console_configs",
]


class BootProcessScript(AnalysisScript):
    """Boot process analysis script."""

    def __init__(self) -> None:
        """Initialize boot process analysis script."""
        super().__init__(
            description="Analyze boot process and partition layout",
            title="Boot process and partition layout analysis",
            simple_fields=SIMPLE_FIELDS,
            complex_fields=COMPLEX_FIELDS,
        )

    def analyze(self, firmware_path: str) -> AnalysisBase:
        """Run boot process analysis on firmware.

        Args:
            firmware_path: Path to firmware file

        Returns:
            BootProcessAnalysis results
        """
        extract_dir = self.initialize_extraction(firmware_path, need_rootfs=False)
        offsets = self.load_offsets()
        return analyze_boot_process(firmware_path, extract_dir, offsets)

    def post_process(self, analysis: AnalysisBase) -> None:
        """Generate legacy markdown file.

        Args:
            analysis: Completed boot process analysis
        """
        section("Generating markdown report")
        md_output = self.output_dir / "boot-process.md"

        if isinstance(analysis, BootProcessAnalysis):
            generate_markdown(analysis, md_output)


if __name__ == "__main__":
    BootProcessScript().run()
