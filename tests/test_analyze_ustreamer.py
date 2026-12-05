"""Unit tests for scripts/analyze_ustreamer.py."""

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from analyze_ustreamer import (
    ELF32_SHDR_FMT,
    ELF32_SYM_FMT,
    ELF_MAGIC,
    SHT_DYNSYM,
    SHT_SYMTAB,
    analyze_ustreamer_binary,
    parse_elf32,
)


def _build_synthetic_ustreamer_elf() -> bytes:
    """Build a minimal ELF32 LE binary with .debug_info, .symtab, .dynsym, and RV1126 strings."""
    shstrtab = (
        b"\x00.text\x00.rodata\x00.debug_info\x00.strtab\x00"
        b".symtab\x00.dynstr\x00.dynsym\x00.shstrtab\x00"
    )
    rodata = (
        b"<h3>&micro;Streamer v6.37</h3>\x00"
        b"RV1126-H264\x00RV1126-H265\x00RV1126-MJPEG\x00"
        b"--rv1126-sink\x00--rv1126-capture-device\x00"
        b"us_rv1126_encoder_s\x00RV1126_ENCODER_FORMAT\x00"
        b"/proc/gl-hw-info/hdmipatch\x00/sys/bus/i2c/devices/%s/resolution\x00"
        b"ustreamer/rv1126/rv1126.c\x00"
    )
    strtab = b"\x00us_rv1126_encoder_init\x00us_rv1126_get_frame\x00"
    dynstr = b"\x00RK_MPI_SYS_Init\x00RK_MPI_VENC_CreateChn\x00"

    symtab = b"".join(
        [
            struct.pack(ELF32_SYM_FMT, 0, 0, 0, 0, 0, 0),
            struct.pack(ELF32_SYM_FMT, 1, 0x36E84, 5528, 0x12, 0, 1),
            struct.pack(
                ELF32_SYM_FMT,
                1 + len(b"us_rv1126_encoder_init\x00"),
                0x3841C,
                1764,
                0x12,
                0,
                1,
            ),
        ]
    )
    dynsym = b"".join(
        [
            struct.pack(ELF32_SYM_FMT, 0, 0, 0, 0, 0, 0),
            struct.pack(ELF32_SYM_FMT, 1, 0, 0, 0x12, 0, 0),
            struct.pack(ELF32_SYM_FMT, 1 + len(b"RK_MPI_SYS_Init\x00"), 0, 0, 0x12, 0, 0),
        ]
    )

    buf = bytearray(0x100)
    offsets: dict[str, tuple[int, int]] = {}
    for name, payload in [
        (".text", b"\x00" * 16),
        (".rodata", rodata),
        (".debug_info", b"\x01\x02\x03\x04"),
        (".strtab", strtab),
        (".symtab", symtab),
        (".dynstr", dynstr),
        (".dynsym", dynsym),
        (".shstrtab", shstrtab),
    ]:
        while len(buf) % 4:
            buf.append(0)
        offsets[name] = (len(buf), len(payload))
        buf.extend(payload)

    while len(buf) % 4:
        buf.append(0)
    shoff = len(buf)

    def sh_name(label: str) -> int:
        return shstrtab.index(label.encode("ascii") + b"\x00")

    shdrs = [
        (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        (sh_name(".text"), 1, 6, 0x10000, *offsets[".text"], 0, 0, 4, 0),
        (sh_name(".rodata"), 1, 2, 0x20000, *offsets[".rodata"], 0, 0, 4, 0),
        (sh_name(".debug_info"), 1, 0, 0, *offsets[".debug_info"], 0, 0, 1, 0),
        (sh_name(".strtab"), 3, 0, 0, *offsets[".strtab"], 0, 0, 1, 0),
        (sh_name(".symtab"), SHT_SYMTAB, 0, 0, *offsets[".symtab"], 4, 1, 4, 16),
        (sh_name(".dynstr"), 3, 0, 0, *offsets[".dynstr"], 0, 0, 1, 0),
        (sh_name(".dynsym"), SHT_DYNSYM, 0, 0, *offsets[".dynsym"], 6, 1, 4, 16),
        (sh_name(".shstrtab"), 3, 0, 0, *offsets[".shstrtab"], 0, 0, 1, 0),
    ]
    for sh in shdrs:
        buf.extend(struct.pack(ELF32_SHDR_FMT, *sh))

    # Write ELF32 header
    buf[0:4] = ELF_MAGIC
    buf[4] = 1  # ELFCLASS32
    buf[5] = 1  # ELFDATA2LSB
    buf[6] = 1
    struct.pack_into("<I", buf, 32, shoff)
    struct.pack_into("<HHH", buf, 46, 40, len(shdrs), 8)
    return bytes(buf)


def test_parse_elf32_rejects_non_elf() -> None:
    """parse_elf32 raises ValueError on invalid ELF input."""
    with pytest.raises(ValueError, match="not a valid ELF"):
        parse_elf32(b"hello world")


def test_analyze_ustreamer_binary_extracts_rv1126_artifacts(tmp_path: Path) -> None:
    """Full analyzer recovers DWARF status, RV1126 funcs, RK_MPI imports, and CLI options."""
    bin_path = tmp_path / "ustreamer"
    bin_path.write_bytes(_build_synthetic_ustreamer_elf())

    result = analyze_ustreamer_binary(bin_path)
    assert result.ustreamer_version == "6.37"
    assert result.has_dwarf_debug_info is True
    assert result.dwarf_sections == [".debug_info"]
    assert result.rv1126_function_count == 2
    assert result.rv1126_total_code_bytes == 5528 + 1764
    assert result.rk_mpi_imports == ["RK_MPI_SYS_Init", "RK_MPI_VENC_CreateChn"]
    assert result.rv1126_cli_options == ["--rv1126-capture-device", "--rv1126-sink"]
    assert result.rv1126_encoder_types == ["RV1126-MJPEG", "RV1126-H264", "RV1126-H265"]
    assert "/proc/gl-hw-info/hdmipatch" in result.kernel_integration_paths
    assert result.embedded_source_files == ["ustreamer/rv1126/rv1126.c"]
