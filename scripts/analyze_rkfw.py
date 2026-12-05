#!/usr/bin/env python3
"""Analyze Rockchip RKFW/RKAF firmware image container and embedded partition table.

Statically parses the ``RKFW`` outer container header, ``MiniLoaderAll.bin``
header magic, embedded ``RKAF`` archive header and 112-byte partition entries,
embedded ``PARM`` (``Image/parameter.txt``) GPT partition layout, and verifies
the trailing 32-byte ASCII MD5 integrity checksum. Cross-references
``results/secure_boot.toml`` for signing feasibility assessment.

Usage:
    uv run python3 scripts/analyze_rkfw.py [--firmware PATH] [--write]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import tomlkit

DEFAULT_FIRMWARE = Path("downloads/glkvm-RM1-1.7.2-1128-1764344791.img")
DEFAULT_RESULTS_PATH = Path("results/rkfw.toml")
DEFAULT_SECURE_BOOT_TOML = Path("results/secure_boot.toml")
DEFAULT_UBOOT_TOML = Path("results/uboot.toml")

RKFW_MAGIC = b"RKFW"
RKAF_MAGIC = b"RKAF"
PARM_MAGIC = b"PARM"
RKFW_MIN_HEADER_SIZE = 64
RKAF_HEADER_SIZE = 140
RKAF_ENTRY_SIZE = 112
MD5_TRAILER_LEN = 32
_SECTOR_BYTES = 512
_HEX_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_MTDPART_RE = re.compile(r"([0-9a-fA-Fx-]+)@0x([0-9a-fA-F]+)\(([^)]+)\)")


@dataclass(frozen=True)
class RkafPartitionEntry:
    """Single 112-byte partition entry in the embedded RKAF archive."""

    name: str
    filename: str
    nand_size_sectors: int
    file_offset_hex: str
    nand_addr_hex: str
    padded_2k_blocks: int
    byte_size: int


@dataclass(frozen=True)
class GptPartitionSpec:
    """Partition layout entry parsed from embedded ``parameter.txt`` CMDLINE."""

    name: str
    offset_sectors_hex: str
    size_sectors_hex: str
    size_mib: float | None


@dataclass
class RkfwAnalysis:
    """Structured RKFW/RKAF container and signing analysis."""

    firmware_file: str = ""
    firmware_size: int = 0
    rkfw_magic: str = ""
    rkfw_header_size: int = 0
    rkfw_version_hex: str = ""
    rkfw_code_hex: str = ""
    build_timestamp: str = ""
    chip_id_hex: str = ""
    chip_id_ascii: str = ""
    loader_offset_hex: str = ""
    loader_size: int = 0
    loader_magic: str = ""
    rkaf_offset_hex: str = ""
    rkaf_size: int = 0
    rkaf_magic: str = ""
    rkaf_model: str = ""
    rkaf_machine_id: str = ""
    rkaf_manufacturer: str = ""
    rkaf_entry_count: int = 0
    parameter_firmware_ver: str = ""
    parameter_machine_model: str = ""
    parameter_partition_type: str = ""
    parameter_rootfs_uuid: str = ""
    parameter_cmdline: str = ""
    rkfw_signed_flag: bool = False
    trailer_md5: str = ""
    computed_md5: str = ""
    md5_verified: bool = False
    post_md5_trailer_bytes: int = 0
    fit_signature_algorithm: str = ""
    fit_key_name: str = ""
    uboot_rejects_signed_md5_ota: bool = False
    entries: list[RkafPartitionEntry] = field(default_factory=list)
    gpt_partitions: list[GptPartitionSpec] = field(default_factory=list)


def _decode_cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


def _parse_parameter_block(raw: bytes, analysis: RkfwAnalysis) -> None:
    """Decode Rockchip ``PARM`` header and key/value fields from parameter.txt."""
    if raw[:4] == PARM_MAGIC and len(raw) >= 8:  # noqa: PLR2004
        body_len = struct.unpack("<I", raw[4:8])[0]
        body = raw[8 : 8 + body_len]
    else:
        body = raw
    text = body.decode("ascii", errors="replace")

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("FIRMWARE_VER:"):
            analysis.parameter_firmware_ver = line.split(":", 1)[1].strip()
        elif line.startswith("MACHINE_MODEL:"):
            analysis.parameter_machine_model = line.split(":", 1)[1].strip()
        elif line.startswith("TYPE:"):
            analysis.parameter_partition_type = line.split(":", 1)[1].strip()
        elif line.startswith("uuid:rootfs="):
            analysis.parameter_rootfs_uuid = line.split("=", 1)[1].strip()
        elif line.startswith("CMDLINE:"):
            analysis.parameter_cmdline = line.split(":", 1)[1].strip()

    if analysis.parameter_cmdline:
        parts: list[GptPartitionSpec] = []
        for size_str, off_hex, name in _MTDPART_RE.findall(analysis.parameter_cmdline):
            if size_str == "-":
                size_mib: float | None = None
                size_norm = "-"
            else:
                sectors = int(size_str, 16)
                size_mib = round((sectors * _SECTOR_BYTES) / (1024 * 1024), 2)
                size_norm = f"0x{sectors:08x}"
            parts.append(
                GptPartitionSpec(
                    name=name,
                    offset_sectors_hex=f"0x{int(off_hex, 16):08x}",
                    size_sectors_hex=size_norm,
                    size_mib=size_mib,
                )
            )
        analysis.gpt_partitions = parts


def _compute_prefix_md5(firmware_path: Path, length: int) -> str:
    """Stream-compute MD5 over the first *length* bytes of *firmware_path*."""
    digest = hashlib.md5(usedforsecurity=False)
    remaining = length
    with firmware_path.open("rb") as fh:
        while remaining > 0:
            chunk = fh.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def _load_secure_boot_context(
    secure_boot_toml: Path | None,
    analysis: RkfwAnalysis,
    uboot_toml: Path | None = DEFAULT_UBOOT_TOML,
) -> None:
    """Cross-reference secure_boot.toml and uboot.toml for signing/OTA context."""
    if secure_boot_toml is not None and secure_boot_toml.exists():
        data = tomlkit.loads(secure_boot_toml.read_text(encoding="utf-8"))
        boot_sig = data.get("bootloader_signature")
        if isinstance(boot_sig, dict):
            analysis.fit_signature_algorithm = str(boot_sig.get("algorithm", ""))
            analysis.fit_key_name = str(boot_sig.get("key_name", ""))
        uboot_strings = data.get("uboot_verification_strings", [])
        if isinstance(uboot_strings, list) and any(
            "not support sign image" in str(s) for s in uboot_strings
        ):
            analysis.uboot_rejects_signed_md5_ota = True

    if uboot_toml is not None and uboot_toml.exists():
        uboot_data = tomlkit.loads(uboot_toml.read_text(encoding="utf-8"))
        supported_cmds = uboot_data.get("supported_commands", [])
        if isinstance(supported_cmds, list) and any(
            "not support sign image" in str(s) for s in supported_cmds
        ):
            analysis.uboot_rejects_signed_md5_ota = True


def _parse_rkaf_section(
    fh: Any,
    img_off: int,
    file_size: int,
    analysis: RkfwAnalysis,
) -> None:
    """Parse embedded RKAF header, 112-byte partition entries, and parameter.txt."""
    if img_off + RKAF_HEADER_SIZE > file_size:
        return
    fh.seek(img_off)
    rkaf_hdr = fh.read(RKAF_HEADER_SIZE)
    if rkaf_hdr[:4] != RKAF_MAGIC:
        return

    analysis.rkaf_magic = "RKAF"
    analysis.rkaf_model = _decode_cstr(rkaf_hdr[8:42])
    analysis.rkaf_machine_id = _decode_cstr(rkaf_hdr[42:72])
    analysis.rkaf_manufacturer = _decode_cstr(rkaf_hdr[72:128])
    num_parts = struct.unpack("<I", rkaf_hdr[136:140])[0]
    analysis.rkaf_entry_count = num_parts

    entries: list[RkafPartitionEntry] = []
    param_entry: tuple[int, int] | None = None
    for _ in range(num_parts):
        raw_entry = fh.read(RKAF_ENTRY_SIZE)
        if len(raw_entry) < RKAF_ENTRY_SIZE:
            break
        name = _decode_cstr(raw_entry[0:32])
        fname = _decode_cstr(raw_entry[32:92])
        nand_sz, pos, nand_addr, padded_2k, byte_sz = struct.unpack("<IIIII", raw_entry[92:112])
        entries.append(
            RkafPartitionEntry(
                name=name,
                filename=fname,
                nand_size_sectors=nand_sz,
                file_offset_hex=f"0x{pos:x}",
                nand_addr_hex=f"0x{nand_addr:x}",
                padded_2k_blocks=padded_2k,
                byte_size=byte_sz,
            )
        )
        if name == "parameter" and byte_sz > 0:
            param_entry = (img_off + pos, byte_sz)
    analysis.entries = entries

    if param_entry is not None and param_entry[0] + param_entry[1] <= file_size:
        fh.seek(param_entry[0])
        _parse_parameter_block(fh.read(param_entry[1]), analysis)


def _verify_rkfw_md5(
    fh: Any,
    firmware_path: Path,
    file_size: int,
    rkaf_end: int,
    analysis: RkfwAnalysis,
) -> None:
    """Locate and verify trailing 32-byte ASCII MD5 (handling post-MD5 vendor trailers)."""
    candidates: list[int] = []
    if 0 < rkaf_end <= file_size - MD5_TRAILER_LEN:
        candidates.append(rkaf_end)
    eof_md5_off = file_size - MD5_TRAILER_LEN
    if eof_md5_off > 0 and eof_md5_off not in candidates:
        candidates.append(eof_md5_off)

    for md5_off in candidates:
        fh.seek(md5_off)
        tail = fh.read(MD5_TRAILER_LEN).decode("ascii", errors="replace")
        if _HEX_RE.match(tail):
            analysis.trailer_md5 = tail.lower()
            analysis.computed_md5 = _compute_prefix_md5(firmware_path, md5_off)
            analysis.md5_verified = analysis.trailer_md5 == analysis.computed_md5
            analysis.post_md5_trailer_bytes = file_size - (md5_off + MD5_TRAILER_LEN)
            return


def analyze_rkfw(
    firmware_path: Path,
    secure_boot_toml: Path | None = DEFAULT_SECURE_BOOT_TOML,
    uboot_toml: Path | None = DEFAULT_UBOOT_TOML,
) -> RkfwAnalysis:
    """Parse an RKFW/RKAF Rockchip firmware image and verify its MD5 trailer."""
    if not firmware_path.exists():
        raise FileNotFoundError(f"Firmware image not found: {firmware_path}")

    file_size = firmware_path.stat().st_size
    if file_size < RKFW_MIN_HEADER_SIZE:
        raise ValueError(f"File too small to be RKFW image ({file_size} bytes): {firmware_path}")

    analysis = RkfwAnalysis(
        firmware_file=firmware_path.name,
        firmware_size=file_size,
    )

    with firmware_path.open("rb") as fh:
        hdr = fh.read(RKFW_MIN_HEADER_SIZE)
        if hdr[:4] != RKFW_MAGIC:
            raise ValueError(f"Invalid RKFW magic {hdr[:4]!r} in {firmware_path}")

        analysis.rkfw_magic = "RKFW"
        analysis.rkfw_header_size = struct.unpack("<H", hdr[4:6])[0]
        ver, code = struct.unpack("<II", hdr[6:14])
        yr, mo, dy, hr, mn, sc = struct.unpack("<HBBBBB", hdr[14:21])
        chip, loader_off, loader_sz, img_off, img_sz = struct.unpack("<IIIII", hdr[21:41])

        analysis.rkfw_version_hex = f"0x{ver:08x}"
        analysis.rkfw_code_hex = f"0x{code:08x}"
        analysis.build_timestamp = f"{yr:04d}-{mo:02d}-{dy:02d}T{hr:02d}:{mn:02d}:{sc:02d}"
        analysis.chip_id_hex = f"0x{chip:08x}"
        analysis.chip_id_ascii = struct.pack(">I", chip).decode("ascii", errors="replace")
        analysis.loader_offset_hex = f"0x{loader_off:x}"
        analysis.loader_size = loader_sz
        analysis.rkaf_offset_hex = f"0x{img_off:x}"
        analysis.rkaf_size = img_sz
        # Rockchip sign flag is bit 5 (0x20) of header byte 45 (merge_flag)
        analysis.rkfw_signed_flag = bool(hdr[45] & 0x20)

        if loader_off + 4 <= file_size:
            fh.seek(loader_off)
            analysis.loader_magic = fh.read(4).decode("ascii", errors="replace").strip()

        _parse_rkaf_section(fh, img_off, file_size, analysis)
        _verify_rkfw_md5(fh, firmware_path, file_size, img_off + img_sz, analysis)

    _load_secure_boot_context(secure_boot_toml, analysis, uboot_toml=uboot_toml)
    return analysis


def build_toml(analysis: RkfwAnalysis) -> str:
    """Serialize RkfwAnalysis into deterministic TOML with source metadata."""
    src = "rkfw"
    method = "uv run python3 scripts/analyze_rkfw.py --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) Rockchip RKFW/RKAF Container Analysis"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("firmware_file", analysis.firmware_file),
        ("firmware_size", analysis.firmware_size),
        ("rkfw_magic", analysis.rkfw_magic),
        ("rkfw_header_size", analysis.rkfw_header_size),
        ("rkfw_version_hex", analysis.rkfw_version_hex),
        ("rkfw_code_hex", analysis.rkfw_code_hex),
        ("build_timestamp", analysis.build_timestamp),
        ("chip_id_hex", analysis.chip_id_hex),
        ("chip_id_ascii", analysis.chip_id_ascii),
        ("loader_offset_hex", analysis.loader_offset_hex),
        ("loader_size", analysis.loader_size),
        ("loader_magic", analysis.loader_magic),
        ("rkaf_offset_hex", analysis.rkaf_offset_hex),
        ("rkaf_size", analysis.rkaf_size),
        ("rkaf_magic", analysis.rkaf_magic),
        ("rkaf_model", analysis.rkaf_model),
        ("rkaf_machine_id", analysis.rkaf_machine_id),
        ("rkaf_manufacturer", analysis.rkaf_manufacturer),
        ("rkaf_entry_count", analysis.rkaf_entry_count),
        ("parameter_firmware_ver", analysis.parameter_firmware_ver),
        ("parameter_machine_model", analysis.parameter_machine_model),
        ("parameter_partition_type", analysis.parameter_partition_type),
        ("parameter_rootfs_uuid", analysis.parameter_rootfs_uuid),
        ("parameter_cmdline", analysis.parameter_cmdline),
        ("rkfw_signed_flag", analysis.rkfw_signed_flag),
        ("trailer_md5", analysis.trailer_md5),
        ("computed_md5", analysis.computed_md5),
        ("md5_verified", analysis.md5_verified),
        ("post_md5_trailer_bytes", analysis.post_md5_trailer_bytes),
        ("fit_signature_algorithm", analysis.fit_signature_algorithm),
        ("fit_key_name", analysis.fit_key_name),
        ("uboot_rejects_signed_md5_ota", analysis.uboot_rejects_signed_md5_ota),
        ("gpt_partition_count", len(analysis.gpt_partitions)),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    entry_aot = tomlkit.aot()
    for entry in analysis.entries:
        tbl = tomlkit.table()
        tbl["name"] = entry.name
        tbl["filename"] = entry.filename
        tbl["nand_size_sectors"] = entry.nand_size_sectors
        tbl["file_offset_hex"] = entry.file_offset_hex
        tbl["nand_addr_hex"] = entry.nand_addr_hex
        tbl["padded_2k_blocks"] = entry.padded_2k_blocks
        tbl["byte_size"] = entry.byte_size
        entry_aot.append(tbl)
    doc["entries"] = entry_aot

    doc.add(tomlkit.nl())
    gpt_aot = tomlkit.aot()
    for part in analysis.gpt_partitions:
        tbl = tomlkit.table()
        tbl["name"] = part.name
        tbl["offset_sectors_hex"] = part.offset_sectors_hex
        tbl["size_sectors_hex"] = part.size_sectors_hex
        tbl["size_mib"] = part.size_mib if part.size_mib is not None else -1.0
        gpt_aot.append(tbl)
    doc["gpt_partitions"] = gpt_aot

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyze Rockchip RKFW/RKAF firmware image")
    parser.add_argument(
        "--firmware", type=Path, default=DEFAULT_FIRMWARE, help="Path to RKFW .img file"
    )
    parser.add_argument(
        "--secure-boot-toml",
        type=Path,
        default=DEFAULT_SECURE_BOOT_TOML,
        help="Optional results/secure_boot.toml path",
    )
    parser.add_argument("--write", action="store_true", help="Write results/rkfw.toml")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH, help="Output TOML")
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    analysis = analyze_rkfw(args.firmware, secure_boot_toml=args.secure_boot_toml)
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
