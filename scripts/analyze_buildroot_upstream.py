#!/usr/bin/env python3
"""Compare shipped RM1 rootfs GPL/LGPL packages against gl-inet/buildroot-2018.

Usage:
    uv run python3 scripts/analyze_buildroot_upstream.py [--write] [--format toml|json]

Performs black-box, script-derived Buildroot parity audits without physical hardware:
1. Expands gl-inet/buildroot-2018's RM1 defconfig (including #include fragments) and
   diffs it against the generic Rockchip rockchip_rv1126_rv1109_defconfig.
2. Compares the shipped /busybox.config against the upstream Buildroot BusyBox config.
3. Extracts embedded FFmpeg configure flags from /usr/bin/ffmpeg to verify LGPL vs GPL.
4. Audits /usr/bin/ustreamer (GPL-3.0) for GL.iNet's custom RV1126 hardware encoders,
   Rockchip library linkage, and absence from gl-inet/buildroot-2018.
5. Recovers embedded Buildroot build directory names from shipped ELF binaries.
6. Audits major shipped copyleft (GPL/LGPL) packages for presence, version parity,
   and enablement in gl-inet/buildroot-2018's RM1 defconfig.
"""

import argparse
import re
import struct
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.firmware import extract_firmware, find_squashfs_rootfs, get_firmware_path
from lib.logging import error, info, section, success, warn
from lib.output import output_json, output_toml

BUILDROOT_REPO_URL = "https://github.com/gl-inet/buildroot-2018.git"
DEFAULT_BUILDROOT_CACHE = Path.home() / ".cache" / "glinet-comet-re" / "glinet-buildroot-2018"
RM1_DEFCONFIG_REL = "configs/rockchip_rv1126_rv1109_gl_rm1_defconfig"
BASE_DEFCONFIG_REL = "configs/rockchip_rv1126_rv1109_defconfig"

ELF_MAGIC = b"\x7fELF"
ELF32_CLASS = 1
ELF_DATA_LSB = 1
SHT_SYMTAB = 2
SHT_DYNSYM = 11
ELF32_SHDR_FMT = "<IIIIIIIIII"
ELF32_SYM_FMT = "<IIIBBH"

_BUILD_DIR_RE = re.compile(
    rb"/workspaces/[^/\x00\s]+/[^/\x00\s]+/buildroot/output/[^/\x00\s]+/build/([A-Za-z0-9_.+-]+)"
)
_DT_LIB_RE = re.compile(rb"lib[A-Za-z0-9_+.-]+\.so(?:\.[0-9]+)*")
_USTREAMER_RV1126_MARKERS = (
    "rv1126_h264_encoder",
    "rv1126_h265_encoder",
    "rv1126_mjpeg_encoder",
)
_USTREAMER_RV1126_STR_RE = re.compile(
    r"rkmpp|rkmedia|rv1126|libeasymedia|libthird_media", re.IGNORECASE
)
_USTREAMER_ARTIFACTS = (
    "usr/bin/ustreamer",
    "usr/bin/ustreamer-dump",
    "usr/lib/ustreamer/janus/libjanus_ustreamer.so",
    "usr/lib/python3.12/site-packages/ustreamer.cpython-312-arm-linux-gnueabihf.so",
)


@dataclass(frozen=True, slots=True)
class PackageAuditSpec:
    """Specification for auditing one shipped copyleft package against Buildroot."""

    package: str
    buildroot_pkg: str
    br2_symbol: str
    shipped_relpath: str
    license: str
    version_kind: str  # "regex", "elf_sym", "build_dir", "dist_info", "none"
    version_pattern: str = ""
    version_relpath: str = ""
    default_enabled: bool = False
    selected_by: tuple[str, ...] = ()


# Major copyleft (GPL/LGPL) packages present in the shipped RM1 rootfs
_COPYLEFT_AUDIT_SPECS: tuple[PackageAuditSpec, ...] = (
    PackageAuditSpec(
        package="busybox",
        buildroot_pkg="busybox",
        br2_symbol="BR2_PACKAGE_BUSYBOX",
        shipped_relpath="bin/busybox",
        license="GPL-2.0",
        version_kind="regex",
        version_pattern=r"BusyBox v([0-9]+\.[0-9]+\.[0-9]+)",
        default_enabled=True,
    ),
    PackageAuditSpec(
        package="ustreamer",
        buildroot_pkg="ustreamer",
        br2_symbol="BR2_PACKAGE_USTREAMER",
        shipped_relpath="usr/bin/ustreamer",
        license="GPL-3.0",
        version_kind="regex",
        version_pattern=r"&micro;Streamer v([0-9]+\.[0-9]+)",
    ),
    PackageAuditSpec(
        package="janus-gateway",
        buildroot_pkg="janus-gateway",
        br2_symbol="BR2_PACKAGE_JANUS_GATEWAY",
        shipped_relpath="usr/bin/janus",
        license="GPL-3.0",
        version_kind="elf_sym",
        version_pattern="janus_version_string",
    ),
    PackageAuditSpec(
        package="ffmpeg",
        buildroot_pkg="ffmpeg",
        br2_symbol="BR2_PACKAGE_FFMPEG",
        shipped_relpath="usr/bin/ffmpeg",
        license="LGPL-3.0 (--disable-gpl --enable-version3)",
        version_kind="regex",
        version_pattern=r"FFmpeg version ([0-9]+\.[0-9]+(?:\.[0-9]+)?)",
        version_relpath="usr/lib/libavutil.so.56.22.100",
    ),
    PackageAuditSpec(
        package="htop",
        buildroot_pkg="htop",
        br2_symbol="BR2_PACKAGE_HTOP",
        shipped_relpath="usr/bin/htop",
        license="GPL-2.0+",
        version_kind="regex",
        version_pattern=r"htop ([0-9]+\.[0-9]+\.[0-9]+)",
    ),
    PackageAuditSpec(
        package="wireguard-tools",
        buildroot_pkg="wireguard",
        br2_symbol="BR2_PACKAGE_WIREGUARD",
        shipped_relpath="usr/bin/wg",
        license="GPL-2.0",
        version_kind="regex",
        version_pattern=r"\b(1\.0\.[0-9]{8}|0\.0\.[0-9]{8})\b",
    ),
    PackageAuditSpec(
        package="i2c-tools",
        buildroot_pkg="i2c-tools",
        br2_symbol="BR2_PACKAGE_I2C_TOOLS",
        shipped_relpath="usr/sbin/i2cdetect",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="build_dir",
        version_pattern="i2c-tools-",
    ),
    PackageAuditSpec(
        package="linux-tools-perf",
        buildroot_pkg="linux-tools",
        br2_symbol="BR2_PACKAGE_LINUX_TOOLS_PERF",
        shipped_relpath="usr/bin/perf",
        license="GPL-2.0",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="coreutils",
        buildroot_pkg="coreutils",
        br2_symbol="BR2_PACKAGE_COREUTILS",
        shipped_relpath="usr/bin/coreutils",
        license="GPL-3.0+",
        version_kind="regex",
        version_pattern=r"\b(8\.30)\b",
    ),
    PackageAuditSpec(
        package="bluez5_utils",
        buildroot_pkg="bluez5_utils",
        br2_symbol="BR2_PACKAGE_BLUEZ5_UTILS",
        shipped_relpath="usr/sbin/bluetoothd",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="regex",
        version_pattern=r"\b(5\.50)\b",
    ),
    PackageAuditSpec(
        package="bash",
        buildroot_pkg="bash",
        br2_symbol="BR2_PACKAGE_BASH",
        shipped_relpath="bin/bash",
        license="GPL-3.0+",
        version_kind="regex",
        version_pattern=r"\b(4\.4\.12)\b",
    ),
    PackageAuditSpec(
        package="valgrind",
        buildroot_pkg="valgrind",
        br2_symbol="BR2_PACKAGE_VALGRIND",
        shipped_relpath="usr/bin/valgrind",
        license="GPL-2.0",
        version_kind="build_dir",
        version_pattern="valgrind-",
    ),
    PackageAuditSpec(
        package="iptables",
        buildroot_pkg="iptables",
        br2_symbol="BR2_PACKAGE_IPTABLES",
        shipped_relpath="usr/sbin/xtables-multi",
        license="GPL-2.0",
        version_kind="regex",
        version_pattern=r"\b(1\.6\.1)\b",
    ),
    PackageAuditSpec(
        package="socat",
        buildroot_pkg="socat",
        br2_symbol="BR2_PACKAGE_SOCAT",
        shipped_relpath="usr/bin/socat",
        license="GPL-2.0 with OpenSSL exception",
        version_kind="regex",
        version_pattern=r"\b(1\.7\.3\.2)\b",
    ),
    PackageAuditSpec(
        package="wget",
        buildroot_pkg="wget",
        br2_symbol="BR2_PACKAGE_WGET",
        shipped_relpath="usr/bin/wget",
        license="GPL-3.0+",
        version_kind="regex",
        version_pattern=r"\b(1\.19\.2)\b",
    ),
    PackageAuditSpec(
        package="xz",
        buildroot_pkg="xz",
        br2_symbol="BR2_PACKAGE_XZ",
        shipped_relpath="usr/bin/xz",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="regex",
        version_pattern=r"\b(5\.2\.3)\b",
    ),
    PackageAuditSpec(
        package="fio",
        buildroot_pkg="fio",
        br2_symbol="BR2_PACKAGE_FIO",
        shipped_relpath="usr/bin/fio",
        license="GPL-2.0",
        version_kind="build_dir",
        version_pattern="fio-",
    ),
    PackageAuditSpec(
        package="attr",
        buildroot_pkg="attr",
        br2_symbol="BR2_PACKAGE_ATTR",
        shipped_relpath="usr/bin/attr",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="build_dir",
        version_pattern="attr-",
    ),
    PackageAuditSpec(
        package="ubus",
        buildroot_pkg="ubus",
        br2_symbol="BR2_PACKAGE_UBUS",
        shipped_relpath="usr/bin/ubus",
        license="LGPL-2.1",
        version_kind="build_dir",
        version_pattern="ubus-",
    ),
    PackageAuditSpec(
        package="libuci",
        buildroot_pkg="libuci",
        br2_symbol="BR2_PACKAGE_LIBUCI",
        shipped_relpath="usr/bin/uci",
        license="LGPL-2.1 / GPL-2.0",
        version_kind="build_dir",
        version_pattern="libuci-",
    ),
    PackageAuditSpec(
        package="libgpiod",
        buildroot_pkg="libgpiod",
        br2_symbol="BR2_PACKAGE_LIBGPIOD",
        shipped_relpath="usr/lib/libgpiod.so.0.3.2",
        license="LGPL-2.1+",
        version_kind="build_dir",
        version_pattern="libgpiod-",
    ),
    PackageAuditSpec(
        package="cifs-utils",
        buildroot_pkg="cifs-utils",
        br2_symbol="BR2_PACKAGE_CIFS_UTILS",
        shipped_relpath="sbin/mount.cifs",
        license="GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="exfat-utils",
        buildroot_pkg="exfat-utils",
        br2_symbol="BR2_PACKAGE_EXFAT_UTILS",
        shipped_relpath="sbin/mkexfatfs",
        license="GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="iproute2",
        buildroot_pkg="iproute2",
        br2_symbol="BR2_PACKAGE_IPROUTE2",
        shipped_relpath="sbin/ip",
        license="GPL-2.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="screen",
        buildroot_pkg="screen",
        br2_symbol="BR2_PACKAGE_SCREEN",
        shipped_relpath="usr/bin/screen",
        license="GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="gdb",
        buildroot_pkg="gdb",
        br2_symbol="BR2_PACKAGE_GDB",
        shipped_relpath="usr/bin/gdb",
        license="GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="e2fsprogs",
        buildroot_pkg="e2fsprogs",
        br2_symbol="BR2_PACKAGE_E2FSPROGS",
        shipped_relpath="sbin/e2fsck",
        license="GPL-2.0",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="dosfstools",
        buildroot_pkg="dosfstools",
        br2_symbol="BR2_PACKAGE_DOSFSTOOLS",
        shipped_relpath="sbin/mkfs.fat",
        license="GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="procps-ng",
        buildroot_pkg="procps-ng",
        br2_symbol="BR2_PACKAGE_PROCPS_NG",
        shipped_relpath="bin/ps",
        license="GPL-2.0+ / LGPL-2.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="connman",
        buildroot_pkg="connman",
        br2_symbol="BR2_PACKAGE_CONNMAN",
        shipped_relpath="usr/sbin/connmand",
        license="GPL-2.0",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="alsa-utils",
        buildroot_pkg="alsa-utils",
        br2_symbol="BR2_PACKAGE_ALSA_UTILS",
        shipped_relpath="usr/bin/aplay",
        license="GPL-2.0",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="alsa-lib",
        buildroot_pkg="alsa-lib",
        br2_symbol="BR2_PACKAGE_ALSA_LIB",
        shipped_relpath="usr/lib/libasound.so.2.0.0",
        license="LGPL-2.1+ / GPL-2.0+",
        version_kind="none",
        selected_by=("BR2_PACKAGE_ALSA_UTILS", "BR2_PACKAGE_ALSA_PLUGINS"),
    ),
    PackageAuditSpec(
        package="libmad",
        buildroot_pkg="libmad",
        br2_symbol="BR2_PACKAGE_LIBMAD",
        shipped_relpath="usr/lib/libmad.so.0.2.1",
        license="GPL-2.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="libv4l",
        buildroot_pkg="libv4l",
        br2_symbol="BR2_PACKAGE_LIBV4L",
        shipped_relpath="usr/bin/v4l2-ctl",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="stress-ng",
        buildroot_pkg="stress-ng",
        br2_symbol="BR2_PACKAGE_STRESS_NG",
        shipped_relpath="usr/bin/stress-ng",
        license="GPL-2.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="iputils",
        buildroot_pkg="iputils",
        br2_symbol="BR2_PACKAGE_IPUTILS",
        shipped_relpath="bin/ping",
        license="GPL-2.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="dbus",
        buildroot_pkg="dbus",
        br2_symbol="BR2_PACKAGE_DBUS",
        shipped_relpath="usr/bin/dbus-daemon",
        license="GPL-2.0+ or AFL-2.1",
        version_kind="none",
        selected_by=("BR2_PACKAGE_DBUS_GLIB", "BR2_PACKAGE_CONNMAN", "BR2_PACKAGE_BLUEZ5_UTILS"),
    ),
    PackageAuditSpec(
        package="libglib2",
        buildroot_pkg="libglib2",
        br2_symbol="BR2_PACKAGE_LIBGLIB2",
        shipped_relpath="usr/lib/libglib-2.0.so.0.6400.4",
        license="LGPL-2.1+",
        version_kind="none",
        selected_by=("BR2_PACKAGE_DBUS_GLIB", "BR2_PACKAGE_CONNMAN", "BR2_PACKAGE_BLUEZ5_UTILS"),
    ),
    PackageAuditSpec(
        package="nettle",
        buildroot_pkg="nettle",
        br2_symbol="BR2_PACKAGE_NETTLE",
        shipped_relpath="usr/lib/libnettle.so.6.4",
        license="LGPL-3.0+ / GPL-2.0+",
        version_kind="build_dir",
        version_pattern="nettle-",
    ),
    PackageAuditSpec(
        package="gnutls",
        buildroot_pkg="gnutls",
        br2_symbol="BR2_PACKAGE_GNUTLS",
        shipped_relpath="usr/lib/libgnutls.so.30.14.9",
        license="LGPL-2.1+ / GPL-3.0+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="live555",
        buildroot_pkg="live555",
        br2_symbol="BR2_PACKAGE_LIVE555",
        shipped_relpath="usr/lib/libliveMedia.so.61.0.0",
        license="LGPL-2.1+",
        version_kind="none",
    ),
    PackageAuditSpec(
        package="util-linux",
        buildroot_pkg="util-linux",
        br2_symbol="BR2_PACKAGE_UTIL_LINUX",
        shipped_relpath="sbin/fdisk",
        license="GPL-2.0+ / LGPL-2.1+",
        version_kind="none",
        selected_by=("BR2_PACKAGE_E2FSPROGS", "BR2_ROOTFS_DEVICE_CREATION_DYNAMIC_EUDEV"),
    ),
)


@dataclass(frozen=True, slots=True)
class CopyleftPackageAudit:
    """Audit outcome for a single shipped copyleft package."""

    package: str
    license: str
    shipped_path: str
    shipped_version: str
    in_upstream_buildroot: bool
    upstream_version: str
    enabled_in_rm1_defconfig: str
    status: str


@dataclass(slots=True)
class BuildrootUpstreamAnalysis(AnalysisBase):
    """Structured results from shipped rootfs vs. gl-inet/buildroot-2018 audit."""

    upstream_buildroot_commit: str | None = None
    rm1_defconfig_path: str | None = None
    base_defconfig_path: str | None = None
    rm1_defconfig_added_enabled_count: int = 0
    rm1_defconfig_disabled_count: int = 0
    rm1_defconfig_expanded_enabled_count: int = 0
    busybox_config_present_in_rootfs: bool = False
    busybox_config_upstream_path: str | None = None
    busybox_config_diff_count: int = 0
    busybox_config_exact_match: bool = False
    ffmpeg_configure_flags: str | None = None
    ffmpeg_gpl_enabled: bool = False
    ffmpeg_version3_enabled: bool = False
    ffmpeg_rkmpp_enabled: bool = False
    ffmpeg_librga_enabled: bool = False
    ffmpeg_enabled_in_rm1_defconfig: bool = False
    ustreamer_shipped_version: str | None = None
    ustreamer_present_in_upstream_buildroot: bool = False
    ustreamer_rv1126_string_count: int = 0
    ustreamer_rv1126_encoder_markers: list[str] = field(default_factory=list)
    ustreamer_linked_rockchip_libs: list[str] = field(default_factory=list)
    ustreamer_shipped_artifacts: list[str] = field(default_factory=list)
    embedded_buildroot_build_dirs_count: int = 0
    embedded_buildroot_build_dirs: list[str] = field(default_factory=list)
    copyleft_packages_audited: int = 0
    copyleft_missing_from_buildroot_count: int = 0
    copyleft_version_mismatch_count: int = 0
    copyleft_not_enabled_in_defconfig_count: int = 0
    copyleft_enabled_match_count: int = 0
    copyleft_packages: list[dict[str, Any]] = field(default_factory=list)
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def set_field(self, name: str, value: Any, *, source: str, method: str) -> None:
        """Assign *value* to field *name* and record its provenance metadata."""
        setattr(self, name, value)
        self.add_metadata(name, source=source, method=method)


def expand_buildroot_defconfig(
    defconfig_path: Path, include_dir: Path, seen: set[Path] | None = None
) -> dict[str, str | None]:
    """Expand a Rockchip Buildroot defconfig, following #include directives."""
    visited = seen if seen is not None else set()
    config: dict[str, str | None] = {}

    for raw_line in defconfig_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        inc_match = re.match(r'#include\s+"([^"]+)"', line)
        if inc_match:
            inc_path = include_dir / inc_match.group(1)
            if inc_path.exists() and inc_path not in visited:
                visited.add(inc_path)
                config.update(expand_buildroot_defconfig(inc_path, include_dir, visited))
            continue

        unset_match = re.match(r"#\s*(BR2_[A-Z0-9_]+)\s+is not set", line)
        if unset_match:
            config[unset_match.group(1)] = None
            continue

        set_match = re.match(r"(BR2_[A-Z0-9_]+)=(.*)", line)
        if set_match:
            config[set_match.group(1)] = set_match.group(2)

    return config


def parse_defconfig_direct(path: Path) -> tuple[dict[str, str], set[str]]:
    """Parse direct BR2_* assignments and unsets in a single defconfig file."""
    enabled: dict[str, str] = {}
    disabled: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        unset_match = re.match(r"#\s*(BR2_[A-Z0-9_]+)\s+is not set", line)
        if unset_match:
            disabled.add(unset_match.group(1))
            continue
        set_match = re.match(r"(BR2_[A-Z0-9_]+)=(.*)", line)
        if set_match:
            enabled[set_match.group(1)] = set_match.group(2)
    return enabled, disabled


def parse_kconfig(text: str) -> dict[str, str]:
    """Parse a Kconfig (.config) file into {CONFIG_KEY: value_or_n}."""
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("CONFIG_") and "=" in line:
            key, val = line.split("=", 1)
            parsed[key] = val
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            key = line[2 : -len(" is not set")]
            parsed[key] = "n"
    return parsed


def diff_kconfigs(
    shipped_text: str, upstream_text: str
) -> list[tuple[str, str | None, str | None]]:
    """Return sorted (key, shipped_val, upstream_val) semantic differences."""
    shipped = parse_kconfig(shipped_text)
    upstream = parse_kconfig(upstream_text)
    diffs: list[tuple[str, str | None, str | None]] = []
    for key in sorted(set(shipped) | set(upstream)):
        if shipped.get(key) != upstream.get(key):
            diffs.append((key, shipped.get(key), upstream.get(key)))
    return diffs


def read_elf32_string_symbol(elf_bytes: bytes, symbol_name: str) -> str | None:
    """Resolve a C `const char *` global symbol's pointed-to string in an ELF32 LE binary."""
    if len(elf_bytes) < 52 or elf_bytes[:4] != ELF_MAGIC:  # noqa: PLR2004
        return None
    if elf_bytes[4] != ELF32_CLASS or elf_bytes[5] != ELF_DATA_LSB:
        return None

    (e_shoff,) = struct.unpack_from("<I", elf_bytes, 32)
    e_shentsize, e_shnum, _ = struct.unpack_from("<HHH", elf_bytes, 46)
    if e_shoff == 0 or e_shnum == 0:
        return None

    sections = [
        struct.unpack_from(ELF32_SHDR_FMT, elf_bytes, e_shoff + i * e_shentsize)
        for i in range(e_shnum)
    ]

    def vaddr_to_offset(vaddr: int) -> int | None:
        for sh in sections:
            sh_addr, sh_off, sh_size = sh[3], sh[4], sh[5]
            if sh_addr and sh_addr <= vaddr < sh_addr + sh_size:
                return int(sh_off + (vaddr - sh_addr))
        return None

    for sh in sections:
        if sh[1] not in (SHT_SYMTAB, SHT_DYNSYM) or sh[9] == 0:
            continue
        strtab_off = sections[sh[6]][4]
        for sym_off in range(sh[4], sh[4] + sh[5], sh[9]):
            st_name, st_val, _, _, _, _ = struct.unpack_from(ELF32_SYM_FMT, elf_bytes, sym_off)
            end = elf_bytes.find(b"\x00", strtab_off + st_name)
            if end == -1:
                continue
            name = elf_bytes[strtab_off + st_name : end].decode("ascii", errors="ignore")
            if name != symbol_name:
                continue
            ptr_off = vaddr_to_offset(st_val)
            if ptr_off is None or ptr_off + 4 > len(elf_bytes):
                continue
            (str_vaddr,) = struct.unpack_from("<I", elf_bytes, ptr_off)
            str_off = vaddr_to_offset(str_vaddr)
            if str_off is None:
                continue
            str_end = elf_bytes.find(b"\x00", str_off)
            if str_end != -1:
                return elf_bytes[str_off:str_end].decode("ascii", errors="ignore")
    return None


def extract_ffmpeg_configure_flags(ffmpeg_bin: Path) -> str | None:
    """Extract embedded `--enable-cross-compile ...` configure string from ffmpeg binary."""
    if not ffmpeg_bin.is_file():
        return None
    data = ffmpeg_bin.read_bytes()
    match = re.search(rb"(--enable-cross-compile [^\x00]{20,4000})\x00", data)
    if match:
        return match.group(1).decode("ascii", errors="ignore").strip()
    return None


def scan_embedded_buildroot_dirs(rootfs: Path) -> list[str]:
    """Scan all ELF files in rootfs for embedded Buildroot build/<pkg-ver> paths."""
    found: set[str] = set()
    for path in rootfs.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open("rb") as fh:
                head = fh.read(4)
                if head != ELF_MAGIC:
                    continue
                data = head + fh.read()
        except OSError:
            continue
        for match in _BUILD_DIR_RE.finditer(data):
            found.add(match.group(1).decode("ascii", errors="ignore"))
    return sorted(found)


def parse_buildroot_package_version(buildroot_repo: Path, pkg_name: str) -> tuple[bool, str]:
    """Return (exists_in_buildroot, version_string) from package/<pkg>/<pkg>.mk."""
    pkg_dir = buildroot_repo / "package" / pkg_name
    if not pkg_dir.is_dir():
        return False, ""
    mk_path = pkg_dir / f"{pkg_name}.mk"
    if not mk_path.is_file():
        return True, "unknown"
    text = mk_path.read_text(encoding="utf-8", errors="ignore")
    ver_match = re.search(r"^[A-Z0-9_]+_VERSION\s*=\s*(.+)$", text, re.MULTILINE)
    if not ver_match:
        return True, "unknown"
    raw_ver = ver_match.group(1).strip()
    # Resolve simple $(FOO_VERSION_MAJOR).x references when present in the same .mk
    if "$(" in raw_ver:
        vars_map = dict(re.findall(r"^([A-Z0-9_]+)\s*=\s*(.+)$", text, re.MULTILINE))
        for var_name, var_val in vars_map.items():
            raw_ver = raw_ver.replace(f"$({var_name})", var_val.strip())
    return True, raw_ver.lstrip("v")


def audit_ustreamer(rootfs: Path, buildroot_repo: Path) -> dict[str, Any]:
    """Audit shipped uStreamer binary for version, RV1126 modifications, and upstream absence."""
    ustreamer_bin = rootfs / "usr/bin/ustreamer"
    present_in_br = (buildroot_repo / "package" / "ustreamer").is_dir()
    artifacts = ["/" + rel for rel in _USTREAMER_ARTIFACTS if (rootfs / rel).is_file()]

    if not ustreamer_bin.is_file():
        return {
            "version": None,
            "present_in_buildroot": present_in_br,
            "rv1126_string_count": 0,
            "encoder_markers": [],
            "rockchip_libs": [],
            "artifacts": artifacts,
        }

    data = ustreamer_bin.read_bytes()
    ascii_strings = [s.decode("ascii", errors="ignore") for s in re.findall(rb"[ -~]{5,}", data)]
    ver_match = re.search(rb"&micro;Streamer v([0-9]+\.[0-9]+)", data)
    version = ver_match.group(1).decode("ascii") if ver_match else None

    encoder_markers = [m for m in _USTREAMER_RV1126_MARKERS if m.encode("ascii") in data]
    rv1126_count = sum(1 for s in ascii_strings if _USTREAMER_RV1126_STR_RE.search(s))
    all_libs = {m.decode("ascii") for m in _DT_LIB_RE.findall(data)}
    rk_libs = sorted(
        lib for lib in all_libs if any(tag in lib for tag in ("easymedia", "third_media", "mpp"))
    )

    return {
        "version": version,
        "present_in_buildroot": present_in_br,
        "rv1126_string_count": rv1126_count,
        "encoder_markers": encoder_markers,
        "rockchip_libs": rk_libs,
        "artifacts": artifacts,
    }


def _extract_shipped_version(spec: PackageAuditSpec, bin_path: Path, build_dirs: list[str]) -> str:
    """Extract shipped package version according to *spec*."""
    if spec.version_kind == "build_dir":
        for d in build_dirs:
            if d.startswith(spec.version_pattern):
                return d[len(spec.version_pattern) :]
        return "unknown"

    if not bin_path.is_file() or spec.version_kind == "none":
        return "present"

    data = bin_path.read_bytes()
    if spec.version_kind == "elf_sym":
        sym_val = read_elf32_string_symbol(data, spec.version_pattern)
        return sym_val or "unknown"

    if spec.version_kind == "regex":
        match = re.search(spec.version_pattern.encode("ascii"), data)
        if match:
            return match.group(1).decode("ascii", errors="ignore")
    return "unknown"


def _classify_package_status(
    *,
    package: str,
    in_br: bool,
    shipped_ver: str,
    upstream_ver: str,
    enabled_state: str,
    ustreamer_modified: bool,
) -> str:
    """Classify compliance parity status for one audited copyleft package."""
    if not in_br:
        if package == "ustreamer" and ustreamer_modified:
            return "modified_missing_source"
        return "missing_from_buildroot"

    if (
        shipped_ver not in ("unknown", "present")
        and upstream_ver not in ("", "unknown")
        and shipped_ver != upstream_ver
    ):
        return "version_mismatch"

    if enabled_state in ("no", "explicitly_disabled"):
        return "disabled_in_defconfig"

    return "enabled_version_match"


def audit_copyleft_packages(
    rootfs: Path,
    buildroot_repo: Path,
    expanded_cfg: dict[str, str | None],
    build_dirs: list[str],
    ustreamer_modified: bool,
) -> list[CopyleftPackageAudit]:
    """Audit all configured copyleft packages in shipped rootfs against Buildroot."""
    results: list[CopyleftPackageAudit] = []
    for spec in _COPYLEFT_AUDIT_SPECS:
        bin_path = rootfs / spec.shipped_relpath
        if not bin_path.exists():
            continue

        in_br, upstream_ver = parse_buildroot_package_version(buildroot_repo, spec.buildroot_pkg)
        ver_path = rootfs / spec.version_relpath if spec.version_relpath else bin_path
        shipped_ver = _extract_shipped_version(spec, ver_path, build_dirs)

        if spec.br2_symbol in expanded_cfg:
            enabled_state = (
                "yes" if expanded_cfg[spec.br2_symbol] is not None else "explicitly_disabled"
            )
        elif spec.default_enabled:
            enabled_state = "default_y"
        elif any(expanded_cfg.get(dep) is not None for dep in spec.selected_by):
            enabled_state = "dep_selected"
        else:
            enabled_state = "no"

        status = _classify_package_status(
            package=spec.package,
            in_br=in_br,
            shipped_ver=shipped_ver,
            upstream_ver=upstream_ver,
            enabled_state=enabled_state,
            ustreamer_modified=ustreamer_modified,
        )
        results.append(
            CopyleftPackageAudit(
                package=spec.package,
                license=spec.license,
                shipped_path="/" + spec.shipped_relpath,
                shipped_version=shipped_ver,
                in_upstream_buildroot=in_br,
                upstream_version=upstream_ver or "absent",
                enabled_in_rm1_defconfig=enabled_state,
                status=status,
            )
        )
    return results


def ensure_buildroot_repo(repo_path: Path) -> Path:
    """Ensure a local shallow clone of gl-inet/buildroot-2018 exists at *repo_path*."""
    if (repo_path / ".git").exists():
        return repo_path
    info(f"Cloning {BUILDROOT_REPO_URL} to {repo_path} ...")
    repo_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--depth=1", BUILDROOT_REPO_URL, str(repo_path)],
        check=True,
    )
    return repo_path


def _resolve_rootfs(rootfs_arg: Path | None) -> Path:
    """Resolve extracted SquashFS rootfs directory from argument or firmware extraction."""
    if rootfs_arg is not None:
        if not rootfs_arg.is_dir():
            raise FileNotFoundError(f"Rootfs directory not found: {rootfs_arg}")
        return rootfs_arg

    work_dir = Path("/tmp/fw_analysis")
    fw_path = get_firmware_path(None, Path("downloads"))
    extracted = extract_firmware(fw_path, work_dir)
    return find_squashfs_rootfs(extracted)


def _populate_defconfig(
    analysis: BuildrootUpstreamAnalysis, buildroot_repo: Path
) -> dict[str, str | None]:
    """Compare RM1 defconfig against base RV1126 defconfig and return expanded config."""
    section("Defconfig Comparison")
    rm1_defconfig = buildroot_repo / RM1_DEFCONFIG_REL
    base_defconfig = buildroot_repo / BASE_DEFCONFIG_REL
    include_dir = buildroot_repo / "configs" / "rockchip"

    rm1_direct_en, rm1_direct_dis = parse_defconfig_direct(rm1_defconfig)
    base_direct_en, base_direct_dis = parse_defconfig_direct(base_defconfig)
    expanded_cfg = expand_buildroot_defconfig(rm1_defconfig, include_dir)

    added_enabled = set(rm1_direct_en) - set(base_direct_en)
    added_disabled = rm1_direct_dis - base_direct_dis
    expanded_enabled_count = sum(1 for v in expanded_cfg.values() if v is not None)

    analysis.set_field("rm1_defconfig_path", RM1_DEFCONFIG_REL, source="buildroot", method="path")
    analysis.set_field("base_defconfig_path", BASE_DEFCONFIG_REL, source="buildroot", method="path")
    analysis.set_field(
        "rm1_defconfig_added_enabled_count",
        len(added_enabled),
        source="defconfig_diff",
        method="BR2_*=y options in RM1 defconfig absent from rockchip_rv1126_rv1109_defconfig",
    )
    analysis.set_field(
        "rm1_defconfig_disabled_count",
        len(added_disabled),
        source="defconfig_diff",
        method=(
            "# BR2_* is not set lines added in RM1 defconfig vs rockchip_rv1126_rv1109_defconfig"
        ),
    )
    analysis.set_field(
        "rm1_defconfig_expanded_enabled_count",
        expanded_enabled_count,
        source="defconfig_expand",
        method="count of enabled BR2_* symbols after #include expansion and unset overrides",
    )
    return expanded_cfg


def _populate_busybox(
    analysis: BuildrootUpstreamAnalysis,
    rootfs: Path,
    buildroot_repo: Path,
    expanded_cfg: dict[str, str | None],
) -> None:
    """Compare shipped /busybox.config against upstream Buildroot busybox.config."""
    section("BusyBox Config Parity")
    bb_upstream_rel = (expanded_cfg.get("BR2_PACKAGE_BUSYBOX_CONFIG") or "").strip('"')
    shipped_bb = rootfs / "busybox.config"
    upstream_bb = buildroot_repo / bb_upstream_rel if bb_upstream_rel else None
    bb_present = shipped_bb.is_file()
    bb_diffs = (
        diff_kconfigs(shipped_bb.read_text(errors="ignore"), upstream_bb.read_text(errors="ignore"))
        if bb_present and upstream_bb and upstream_bb.is_file()
        else []
    )
    analysis.set_field(
        "busybox_config_present_in_rootfs",
        bb_present,
        source="rootfs",
        method="test -f /busybox.config",
    )
    analysis.set_field(
        "busybox_config_upstream_path",
        bb_upstream_rel or None,
        source="defconfig_expand",
        method="BR2_PACKAGE_BUSYBOX_CONFIG",
    )
    analysis.set_field(
        "busybox_config_diff_count",
        len(bb_diffs),
        source="kconfig_diff",
        method="semantic CONFIG_* diff between shipped /busybox.config and upstream busybox.config",
    )
    analysis.set_field(
        "busybox_config_exact_match",
        bb_present and bool(upstream_bb and upstream_bb.is_file()) and len(bb_diffs) == 0,
        source="kconfig_diff",
        method="busybox_config_diff_count == 0",
    )


def _populate_ffmpeg(
    analysis: BuildrootUpstreamAnalysis,
    rootfs: Path,
    expanded_cfg: dict[str, str | None],
) -> None:
    """Extract FFmpeg configure flags and check GPL/LGPL and Buildroot enablement."""
    section("FFmpeg Configure Flags")
    ff_flags = extract_ffmpeg_configure_flags(rootfs / "usr/bin/ffmpeg")
    analysis.set_field(
        "ffmpeg_configure_flags",
        ff_flags,
        source="binary_strings",
        method="extract --enable-cross-compile configure string from /usr/bin/ffmpeg",
    )
    analysis.set_field(
        "ffmpeg_gpl_enabled",
        bool(ff_flags and "--enable-gpl" in ff_flags and "--disable-gpl" not in ff_flags),
        source="binary_strings",
        method="check --enable-gpl vs --disable-gpl in ffmpeg configure string",
    )
    analysis.set_field(
        "ffmpeg_version3_enabled",
        bool(ff_flags and "--enable-version3" in ff_flags),
        source="binary_strings",
        method="check --enable-version3 in ffmpeg configure string",
    )
    analysis.set_field(
        "ffmpeg_rkmpp_enabled",
        bool(ff_flags and "--enable-rkmpp" in ff_flags),
        source="binary_strings",
        method="check --enable-rkmpp in ffmpeg configure string",
    )
    analysis.set_field(
        "ffmpeg_librga_enabled",
        bool(ff_flags and "--enable-librga" in ff_flags),
        source="binary_strings",
        method="check --enable-librga in ffmpeg configure string",
    )
    analysis.set_field(
        "ffmpeg_enabled_in_rm1_defconfig",
        expanded_cfg.get("BR2_PACKAGE_FFMPEG") is not None,
        source="defconfig_expand",
        method="BR2_PACKAGE_FFMPEG in expanded RM1 defconfig",
    )


def _populate_ustreamer(
    analysis: BuildrootUpstreamAnalysis, rootfs: Path, buildroot_repo: Path
) -> bool:
    """Audit uStreamer binary for GL.iNet RV1126 modifications and return whether modified."""
    section("uStreamer GPL-3.0 Modification Audit")
    us_info = audit_ustreamer(rootfs, buildroot_repo)
    analysis.set_field(
        "ustreamer_shipped_version",
        us_info["version"],
        source="binary_strings",
        method="extract version string from /usr/bin/ustreamer",
    )
    analysis.set_field(
        "ustreamer_present_in_upstream_buildroot",
        us_info["present_in_buildroot"],
        source="buildroot",
        method="test -d package/ustreamer in gl-inet/buildroot-2018",
    )
    analysis.set_field(
        "ustreamer_rv1126_string_count",
        us_info["rv1126_string_count"],
        source="binary_strings",
        method="count RV1126/RKMPP/RKMEDIA strings in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "ustreamer_rv1126_encoder_markers",
        us_info["encoder_markers"],
        source="binary_strings",
        method="probe custom rv1126_{h264,h265,mjpeg}_encoder symbols in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "ustreamer_linked_rockchip_libs",
        us_info["rockchip_libs"],
        source="binary_strings",
        method="Rockchip media shared library references in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "ustreamer_shipped_artifacts",
        us_info["artifacts"],
        source="rootfs",
        method="locate shipped ustreamer binaries, python module, and Janus plugin",
    )
    return bool(us_info["encoder_markers"])


def _populate_packages(
    analysis: BuildrootUpstreamAnalysis,
    rootfs: Path,
    buildroot_repo: Path,
    expanded_cfg: dict[str, str | None],
    ustreamer_modified: bool,
) -> None:
    """Scan embedded build dirs and audit copyleft packages against gl-inet/buildroot-2018."""
    section("Embedded Buildroot Build Directories")
    build_dirs = scan_embedded_buildroot_dirs(rootfs)
    analysis.set_field(
        "embedded_buildroot_build_dirs_count",
        len(build_dirs),
        source="elf_scan",
        method="count unique buildroot/output/*/build/<dir> paths embedded in shipped ELFs",
    )
    analysis.set_field(
        "embedded_buildroot_build_dirs",
        build_dirs,
        source="elf_scan",
        method="unique buildroot/output/*/build/<dir> paths embedded in shipped ELFs",
    )

    section("Copyleft Package Parity Audit")
    pkg_audits = audit_copyleft_packages(
        rootfs=rootfs,
        buildroot_repo=buildroot_repo,
        expanded_cfg=expanded_cfg,
        build_dirs=build_dirs,
        ustreamer_modified=ustreamer_modified,
    )
    analysis.set_field(
        "copyleft_packages_audited",
        len(pkg_audits),
        source="package_audit",
        method="total shipped copyleft packages audited against gl-inet/buildroot-2018",
    )
    analysis.set_field(
        "copyleft_missing_from_buildroot_count",
        sum(
            1
            for p in pkg_audits
            if p.status in ("missing_from_buildroot", "modified_missing_source")
        ),
        source="package_audit",
        method="shipped copyleft packages absent from gl-inet/buildroot-2018/package/",
    )
    analysis.set_field(
        "copyleft_version_mismatch_count",
        sum(1 for p in pkg_audits if p.status == "version_mismatch"),
        source="package_audit",
        method="shipped copyleft packages whose version differs from gl-inet/buildroot-2018",
    )
    analysis.set_field(
        "copyleft_not_enabled_in_defconfig_count",
        sum(1 for p in pkg_audits if p.status == "disabled_in_defconfig"),
        source="package_audit",
        method="shipped copyleft packages in buildroot-2018 but disabled/unset in RM1 defconfig",
    )
    analysis.set_field(
        "copyleft_enabled_match_count",
        sum(1 for p in pkg_audits if p.status == "enabled_version_match"),
        source="package_audit",
        method="shipped copyleft packages enabled and matching version in gl-inet/buildroot-2018",
    )
    analysis.set_field(
        "copyleft_packages",
        [
            {
                "package": p.package,
                "license": p.license,
                "shipped_path": p.shipped_path,
                "shipped_version": p.shipped_version,
                "in_upstream_buildroot": p.in_upstream_buildroot,
                "upstream_version": p.upstream_version,
                "enabled_in_rm1_defconfig": p.enabled_in_rm1_defconfig,
                "status": p.status,
            }
            for p in pkg_audits
        ],
        source="package_audit",
        method=(
            "shipped rootfs ELF/binary audit vs gl-inet/buildroot-2018 RM1 defconfig and recipes"
        ),
    )


def analyze_buildroot_upstream(rootfs: Path, buildroot_repo: Path) -> BuildrootUpstreamAnalysis:
    """Run the full Buildroot-vs-shipped-rootfs parity audit."""
    analysis = BuildrootUpstreamAnalysis()

    head_proc = subprocess.run(
        ["git", "-C", str(buildroot_repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    analysis.set_field(
        "upstream_buildroot_commit",
        head_proc.stdout.strip(),
        source="git",
        method="git -C glinet-buildroot-2018 rev-parse HEAD",
    )

    expanded_cfg = _populate_defconfig(analysis, buildroot_repo)
    _populate_busybox(analysis, rootfs, buildroot_repo, expanded_cfg)
    _populate_ffmpeg(analysis, rootfs, expanded_cfg)
    ustreamer_modified = _populate_ustreamer(analysis, rootfs, buildroot_repo)
    _populate_packages(analysis, rootfs, buildroot_repo, expanded_cfg, ustreamer_modified)
    return analysis


SIMPLE_FIELDS = [
    "upstream_buildroot_commit",
    "rm1_defconfig_path",
    "base_defconfig_path",
    "rm1_defconfig_added_enabled_count",
    "rm1_defconfig_disabled_count",
    "rm1_defconfig_expanded_enabled_count",
    "busybox_config_present_in_rootfs",
    "busybox_config_upstream_path",
    "busybox_config_diff_count",
    "busybox_config_exact_match",
    "ffmpeg_configure_flags",
    "ffmpeg_gpl_enabled",
    "ffmpeg_version3_enabled",
    "ffmpeg_rkmpp_enabled",
    "ffmpeg_librga_enabled",
    "ffmpeg_enabled_in_rm1_defconfig",
    "ustreamer_shipped_version",
    "ustreamer_present_in_upstream_buildroot",
    "ustreamer_rv1126_string_count",
    "ustreamer_rv1126_encoder_markers",
    "ustreamer_linked_rockchip_libs",
    "ustreamer_shipped_artifacts",
    "embedded_buildroot_build_dirs_count",
    "embedded_buildroot_build_dirs",
    "copyleft_packages_audited",
    "copyleft_missing_from_buildroot_count",
    "copyleft_version_mismatch_count",
    "copyleft_not_enabled_in_defconfig_count",
    "copyleft_enabled_match_count",
]

COMPLEX_FIELDS = ["copyleft_packages"]


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(
        description="Audit shipped RM1 rootfs copyleft packages against gl-inet/buildroot-2018"
    )
    parser.add_argument(
        "--rootfs",
        type=Path,
        default=None,
        help="Path to extracted SquashFS rootfs (default: auto-extract from firmware image)",
    )
    parser.add_argument(
        "--buildroot-repo",
        type=Path,
        default=DEFAULT_BUILDROOT_CACHE,
        help=f"Path to gl-inet/buildroot-2018 clone (default: {DEFAULT_BUILDROOT_CACHE})",
    )
    parser.add_argument(
        "--format",
        choices=["toml", "json"],
        default="toml",
        help="Output format (default: toml)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write TOML results to results/buildroot_upstream.toml",
    )
    args = parser.parse_args()

    try:
        rootfs = _resolve_rootfs(args.rootfs)
        buildroot_repo = ensure_buildroot_repo(args.buildroot_repo)
        analysis = analyze_buildroot_upstream(rootfs, buildroot_repo)
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        error(str(exc))
        sys.exit(1)

    if args.format == "json":
        rendered = output_json(analysis)
    else:
        rendered = output_toml(
            analysis,
            "Shipped RM1 rootfs vs gl-inet/buildroot-2018 parity audit",
            SIMPLE_FIELDS,
            COMPLEX_FIELDS,
        )

    if args.write:
        if args.format != "toml":
            warn("--write always writes TOML to results/buildroot_upstream.toml")
            rendered_toml = output_toml(
                analysis,
                "Shipped RM1 rootfs vs gl-inet/buildroot-2018 parity audit",
                SIMPLE_FIELDS,
                COMPLEX_FIELDS,
            )
        else:
            rendered_toml = rendered
        out_path = Path("results/buildroot_upstream.toml")
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(rendered_toml, encoding="utf-8")
        success(f"Wrote {out_path}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
