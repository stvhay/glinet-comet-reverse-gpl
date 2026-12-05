#!/usr/bin/env python3
"""Analyze GL.iNet's custom RV1126 backend inside shipped /usr/bin/ustreamer (GPL-3.0).

Usage:
    uv run python3 scripts/analyze_ustreamer.py [--write] [--format toml|json]

Performs pure-Python, zero-magic-number ELF32 binary analysis of /usr/bin/ustreamer:
1. Parses ELF32 section headers to detect DWARF debug sections (.debug_info, etc.).
2. Extracts all defined RV1126 encoder functions from .symtab and all imported
   Rockchip RKMEDIA (RK_MPI_*) API symbols from .dynsym.
3. Recovers embedded source paths, custom CLI options (--rv1126-*), encoder type
   names, DWARF type identifiers, and kernel sysfs/procfs integration paths
   (/proc/gl-hw-info/hdmipatch -> /sys/bus/i2c/devices/%s/resolution).
"""

import argparse
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.firmware import extract_firmware, find_squashfs_rootfs, get_firmware_path
from lib.logging import error, section, success, warn
from lib.output import output_json, output_toml

ELF_MAGIC = b"\x7fELF"
ELF32_CLASS = 1
ELF_DATA_LSB = 1
ELF32_HDR_MIN_LEN = 52
SHT_SYMTAB = 2
SHT_DYNSYM = 11
ELF32_SHDR_FMT = "<IIIIIIIIII"
ELF32_SYM_FMT = "<IIIBBH"

_SOURCE_PATH_RE = re.compile(rb"ustreamer/[A-Za-z0-9_./-]+\.[ch]")
_RV1126_CLI_RE = re.compile(rb"--(rv1126-[a-z0-9-]+)")
_RV1126_TYPE_NAMES = (
    "RV1126_ENCODER_FORMAT",
    "rv1126_venc_mode_e",
    "us_rv1126_buffer_s",
    "us_rv1126_encoder_runtime_s",
    "us_rv1126_encoder_s",
    "us_rv1126_init_params_s",
)
_RV1126_ENCODER_NAMES = ("RV1126-MJPEG", "RV1126-H264", "RV1126-H265")
_INTEGRATION_PATHS = (
    "/proc/gl-hw-info/hdmipatch",
    "/sys/bus/i2c/devices/%s/resolution",
    "/dev/video0",
    "/dev/video11",
    "/dev/video31",
)


@dataclass(frozen=True, slots=True)
class Elf32ParsedInfo:
    """Parsed ELF32 sections and symbol tables."""

    section_names: list[str]
    defined_symbols: list[dict[str, Any]]
    undefined_symbols: list[str]


@dataclass(slots=True)
class UstreamerAnalysis(AnalysisBase):
    """Structured analysis of GL.iNet's custom RV1126 uStreamer backend."""

    binary_path: str | None = None
    binary_size: int = 0
    ustreamer_version: str | None = None
    has_dwarf_debug_info: bool = False
    dwarf_sections: list[str] = field(default_factory=list)
    defined_symbol_count: int = 0
    undefined_symbol_count: int = 0
    rv1126_function_count: int = 0
    rv1126_total_code_bytes: int = 0
    rk_mpi_import_count: int = 0
    rk_mpi_imports: list[str] = field(default_factory=list)
    rv1126_cli_options: list[str] = field(default_factory=list)
    rv1126_encoder_types: list[str] = field(default_factory=list)
    rv1126_dwarf_types: list[str] = field(default_factory=list)
    kernel_integration_paths: list[str] = field(default_factory=list)
    embedded_source_files: list[str] = field(default_factory=list)
    rv1126_functions: list[dict[str, Any]] = field(default_factory=list)
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def set_field(self, name: str, value: Any, *, source: str, method: str) -> None:
        """Assign *value* to field *name* and record provenance metadata."""
        setattr(self, name, value)
        self.add_metadata(name, source=source, method=method)


def parse_elf32(elf_bytes: bytes) -> Elf32ParsedInfo:
    """Parse section names, defined symbols, and undefined symbols from ELF32 LE bytes."""
    if len(elf_bytes) < ELF32_HDR_MIN_LEN or elf_bytes[:4] != ELF_MAGIC:
        raise ValueError("Input is not a valid ELF binary")
    if elf_bytes[4] != ELF32_CLASS or elf_bytes[5] != ELF_DATA_LSB:
        raise ValueError("Input is not an ELF32 little-endian binary")

    (e_shoff,) = struct.unpack_from("<I", elf_bytes, 32)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", elf_bytes, 46)
    if e_shoff == 0 or e_shnum == 0:
        return Elf32ParsedInfo([], [], [])

    shs = [
        struct.unpack_from(ELF32_SHDR_FMT, elf_bytes, e_shoff + i * e_shentsize)
        for i in range(e_shnum)
    ]

    shstr_off = shs[e_shstrndx][4] if e_shstrndx < len(shs) else 0
    sec_names: list[str] = []
    for sh in shs:
        if shstr_off:
            end = elf_bytes.find(b"\x00", shstr_off + sh[0])
            name = (
                elf_bytes[shstr_off + sh[0] : end].decode("ascii", errors="ignore")
                if end != -1
                else ""
            )
            if name:
                sec_names.append(name)

    defined: list[dict[str, Any]] = []
    undefined_set: set[str] = set()
    seen_def: set[tuple[str, int]] = set()

    for sh in shs:
        if sh[1] not in (SHT_SYMTAB, SHT_DYNSYM) or sh[9] == 0:
            continue
        strtab_off = shs[sh[6]][4]
        for off in range(sh[4], sh[4] + sh[5], sh[9]):
            st_name, st_val, st_size, _, _, st_shndx = struct.unpack_from(
                ELF32_SYM_FMT, elf_bytes, off
            )
            end = elf_bytes.find(b"\x00", strtab_off + st_name)
            if end <= strtab_off + st_name:
                continue
            sym_name = elf_bytes[strtab_off + st_name : end].decode("ascii", errors="ignore")
            if st_shndx == 0:
                undefined_set.add(sym_name)
            elif (sym_name, st_val) not in seen_def:
                seen_def.add((sym_name, st_val))
                defined.append({"name": sym_name, "vaddr": st_val, "size": st_size})

    return Elf32ParsedInfo(
        section_names=sec_names,
        defined_symbols=defined,
        undefined_symbols=sorted(undefined_set),
    )


def analyze_ustreamer_binary(ustreamer_bin: Path) -> UstreamerAnalysis:
    """Run full ELF32/RV1126 reverse-engineering extraction on *ustreamer_bin*."""
    analysis = UstreamerAnalysis()
    data = ustreamer_bin.read_bytes()

    section("ELF32 & DWARF Inspection")
    elf = parse_elf32(data)
    ver_match = re.search(rb"&micro;Streamer v([0-9]+\.[0-9]+)", data)
    version = ver_match.group(1).decode("ascii") if ver_match else None
    dwarf_secs = sorted(s for s in elf.section_names if s.startswith(".debug_"))

    analysis.set_field("binary_path", "/usr/bin/ustreamer", source="rootfs", method="binary path")
    analysis.set_field(
        "binary_size", len(data), source="filesystem", method="len(/usr/bin/ustreamer)"
    )
    analysis.set_field(
        "ustreamer_version",
        version,
        source="binary_strings",
        method="regex '&micro;Streamer v([0-9]+\\.[0-9]+)' in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "has_dwarf_debug_info",
        ".debug_info" in dwarf_secs,
        source="elf_sections",
        method="presence of .debug_info section in ELF32 section headers",
    )
    analysis.set_field(
        "dwarf_sections",
        dwarf_secs,
        source="elf_sections",
        method="ELF32 section names starting with .debug_",
    )
    analysis.set_field(
        "defined_symbol_count",
        len(elf.defined_symbols),
        source="elf_symtab",
        method="unique defined symbols across .symtab and .dynsym",
    )
    analysis.set_field(
        "undefined_symbol_count",
        len(elf.undefined_symbols),
        source="elf_dynsym",
        method="unique undefined imported symbols across .symtab and .dynsym",
    )

    section("RV1126 Encoder Functions & RKMEDIA Imports")
    rv_funcs = [
        {
            "name": s["name"],
            "vaddr": f"0x{s['vaddr']:08x}",
            "size": s["size"],
        }
        for s in sorted(elf.defined_symbols, key=lambda x: int(x["vaddr"]))
        if s["size"] > 0
        and (
            "rv1126" in str(s["name"]).lower()
            or str(s["name"]) in ("set_encoder_bitrate", "us_stream_resolution_listener")
        )
    ]
    rk_imports = sorted(s for s in elf.undefined_symbols if s.startswith("RK_MPI_"))

    analysis.set_field(
        "rv1126_function_count",
        len(rv_funcs),
        source="elf_symtab",
        method="defined functions matching rv1126 backend in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "rv1126_total_code_bytes",
        sum(int(f["size"]) for f in rv_funcs),
        source="elf_symtab",
        method="sum of ELF symbol sizes for rv1126 backend functions",
    )
    analysis.set_field(
        "rk_mpi_import_count",
        len(rk_imports),
        source="elf_dynsym",
        method="count of imported RK_MPI_* symbols from libeasymedia.so.1",
    )
    analysis.set_field(
        "rk_mpi_imports",
        rk_imports,
        source="elf_dynsym",
        method="imported RK_MPI_* Rockchip RKMEDIA API symbols",
    )
    analysis.set_field(
        "rv1126_functions",
        rv_funcs,
        source="elf_symtab",
        method="ELF32 .symtab entries for GL.iNet RV1126 encoder and listener functions",
    )

    section("CLI Options, Types & Kernel Integration Paths")
    cli_opts = sorted({f"--{m.group(1).decode('ascii')}" for m in _RV1126_CLI_RE.finditer(data)})
    enc_types = [t for t in _RV1126_ENCODER_NAMES if t.encode("ascii") in data]
    dwarf_types = [t for t in _RV1126_TYPE_NAMES if t.encode("ascii") in data]
    integ_paths = [p for p in _INTEGRATION_PATHS if p.encode("ascii") in data]
    src_files = sorted({m.group(0).decode("ascii") for m in _SOURCE_PATH_RE.finditer(data)})

    analysis.set_field(
        "rv1126_cli_options",
        cli_opts,
        source="binary_strings",
        method="regex '--(rv1126-[a-z0-9-]+)' in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "rv1126_encoder_types",
        enc_types,
        source="binary_strings",
        method="probe RV1126-{MJPEG,H264,H265} encoder strings in /usr/bin/ustreamer",
    )
    analysis.set_field(
        "rv1126_dwarf_types",
        dwarf_types,
        source="dwarf_strings",
        method="probe DWARF struct/enum type names from ustreamer/rv1126/rv1126.h",
    )
    analysis.set_field(
        "kernel_integration_paths",
        integ_paths,
        source="binary_strings",
        method="probe /proc/gl-hw-info, /sys/bus/i2c, and /dev/video paths in ustreamer",
    )
    analysis.set_field(
        "embedded_source_files",
        src_files,
        source="binary_strings",
        method="regex 'ustreamer/[A-Za-z0-9_./-]+\\.[ch]' in /usr/bin/ustreamer",
    )

    return analysis


def _resolve_ustreamer_bin(rootfs_arg: Path | None) -> Path:
    """Locate shipped /usr/bin/ustreamer from --rootfs or firmware extraction."""
    if rootfs_arg is not None:
        candidate = rootfs_arg / "usr/bin/ustreamer"
        if not candidate.is_file():
            raise FileNotFoundError(f"ustreamer binary not found at {candidate}")
        return candidate

    work_dir = Path("/tmp/fw_analysis")
    fw_path = get_firmware_path(None, Path("downloads"))
    extracted = extract_firmware(fw_path, work_dir)
    rootfs = find_squashfs_rootfs(extracted)
    candidate = rootfs / "usr/bin/ustreamer"
    if not candidate.is_file():
        raise FileNotFoundError(f"ustreamer binary not found at {candidate}")
    return candidate


SIMPLE_FIELDS = [
    "binary_path",
    "binary_size",
    "ustreamer_version",
    "has_dwarf_debug_info",
    "dwarf_sections",
    "defined_symbol_count",
    "undefined_symbol_count",
    "rv1126_function_count",
    "rv1126_total_code_bytes",
    "rk_mpi_import_count",
    "rk_mpi_imports",
    "rv1126_cli_options",
    "rv1126_encoder_types",
    "rv1126_dwarf_types",
    "kernel_integration_paths",
    "embedded_source_files",
]

COMPLEX_FIELDS = ["rv1126_functions"]


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(
        description="Analyze GL.iNet custom RV1126 backend in shipped /usr/bin/ustreamer"
    )
    parser.add_argument(
        "--rootfs",
        type=Path,
        default=None,
        help="Path to extracted SquashFS rootfs (default: auto-locate from firmware)",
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
        help="Write TOML results to results/ustreamer_rv1126.toml",
    )
    args = parser.parse_args()

    try:
        ustreamer_bin = _resolve_ustreamer_bin(args.rootfs)
        analysis = analyze_ustreamer_binary(ustreamer_bin)
    except (FileNotFoundError, ValueError) as exc:
        error(str(exc))
        sys.exit(1)

    if args.format == "json":
        rendered = output_json(analysis)
    else:
        rendered = output_toml(
            analysis,
            "Shipped /usr/bin/ustreamer GPL-3.0 RV1126 backend analysis",
            SIMPLE_FIELDS,
            COMPLEX_FIELDS,
        )

    if args.write:
        if args.format != "toml":
            warn("--write always writes TOML to results/ustreamer_rv1126.toml")
            rendered_toml = output_toml(
                analysis,
                "Shipped /usr/bin/ustreamer GPL-3.0 RV1126 backend analysis",
                SIMPLE_FIELDS,
                COMPLEX_FIELDS,
            )
        else:
            rendered_toml = rendered
        out_path = Path("results/ustreamer_rv1126.toml")
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(rendered_toml, encoding="utf-8")
        success(f"Wrote {out_path}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
