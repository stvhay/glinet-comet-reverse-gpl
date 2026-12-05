"""Unit tests for scripts/analyze_kernel_drivers.py."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from analyze_kernel_drivers import (
    KALLSYMS_TOKEN_COUNT,
    KernelSymbol,
    analyze_arm32_function,
    decode_kallsyms,
    extract_i2c_registers,
    extract_lt6911c_supported_modes,
    extract_sysfs_attributes,
    slice_driver_symbols,
)


def _encode_arm_bl(src_va: int, dst_va: int) -> int:
    """Encode an unconditional ARM32 BL instruction."""
    diff = (dst_va - (src_va + 8)) >> 2
    return 0xEB000000 | (diff & 0x00FFFFFF)


def _encode_arm_movw(rd: int, imm16: int) -> int:
    """Encode an unconditional ARM32 MOVW Rd, #imm16 instruction."""
    imm4 = (imm16 >> 12) & 0xF
    imm12 = imm16 & 0xFFF
    return 0xE3000000 | (imm4 << 16) | (rd << 12) | imm12


def _encode_arm_movt(rd: int, imm16: int) -> int:
    """Encode an unconditional ARM32 MOVT Rd, #imm16 instruction."""
    imm4 = (imm16 >> 12) & 0xF
    imm12 = imm16 & 0xFFF
    return 0xE3400000 | (imm4 << 16) | (rd << 12) | imm12


def _build_synthetic_vmlinux_with_kallsyms(
    rel_base: int, sym_defs: list[tuple[int, str, str]]
) -> bytes:
    """Build a minimal synthetic vmlinux containing a valid Linux 4.19 kallsyms table."""
    # Ensure at least 260 symbols so n_markers >= 2
    full_syms = list(sym_defs)
    next_off = max(o for o, _, _ in full_syms) + 0x100
    while len(full_syms) < 260:
        full_syms.append((next_off, "t", f"dummy_{len(full_syms)}"))
        next_off += 4

    # Build 256 tokens (printable 2-char tokens so token_index increments >= 2)
    tokens = [f"t{i:02x}" for i in range(KALLSYMS_TOKEN_COUNT)]
    # Map single ASCII chars needed for our symbol names onto low token indices
    used_chars = sorted({ch for _, t, nm in full_syms for ch in (t + nm)})
    char_to_tok: dict[str, int] = {}
    for idx, ch in enumerate(used_chars):
        tokens[idx] = ch if idx > 0 else "AA"
        if idx == 0:
            continue
        char_to_tok[ch] = idx
    # Ensure first char is also mapped (skip idx 0 so vals[1] >= 2 when token 0 has len >= 2)
    if used_chars and used_chars[0] not in char_to_tok:
        char_to_tok[used_chars[0]] = len(used_chars)
        tokens[len(used_chars)] = used_chars[0]

    # Build names stream + markers every 256 symbols
    names_buf = bytearray()
    markers: list[int] = []
    for i, (_, sym_type, nm) in enumerate(full_syms):
        if i % 256 == 0:
            markers.append(len(names_buf))
        encoded = bytes(char_to_tok[ch] for ch in (sym_type + nm))
        names_buf.append(len(encoded))
        names_buf.extend(encoded)

    # Build token_table + token_index
    tok_table = bytearray()
    tok_index: list[int] = []
    for tok in tokens:
        tok_index.append(len(tok_table))
        tok_table.extend(tok.encode("ascii") + b"\x00")

    # Assemble binary: code area (0x1000 bytes), then offsets, rel_base, num_syms, names, markers,
    # token_table, token_index
    buf = bytearray(0x1000)

    def align4() -> None:
        while len(buf) % 4:
            buf.append(0)

    # kallsyms_offsets
    for off, _, _ in full_syms:
        buf.extend(struct.pack("<i", off))
    # kallsyms_relative_base
    buf.extend(struct.pack("<I", rel_base))
    # kallsyms_num_syms
    buf.extend(struct.pack("<I", len(full_syms)))
    # kallsyms_names
    buf.extend(names_buf)
    align4()
    # kallsyms_markers
    for m in markers:
        buf.extend(struct.pack("<I", m))
    align4()
    # kallsyms_token_table
    buf.extend(tok_table)
    align4()
    # kallsyms_token_index
    for idx_val in tok_index:
        buf.extend(struct.pack("<H", idx_val))
    buf.extend(b"\x00" * 64)

    return bytes(buf)


def test_decode_kallsyms_roundtrip() -> None:
    """decode_kallsyms dynamically locates and decodes synthetic kallsyms tables."""
    rel_base = 0xB0008000
    vmlinux = _build_synthetic_vmlinux_with_kallsyms(
        rel_base,
        [
            (0x100, "T", "proc_open"),
            (0x120, "T", "gl_hw_info_probe"),
            (0x200, "t", "lt6911c_probe"),
        ],
    )
    ks = decode_kallsyms(vmlinux)
    assert ks.relative_base == rel_base
    assert len(ks.symbols) == 260
    assert ks.symbols[0].name == "proc_open"
    assert ks.symbols[0].vaddr == rel_base + 0x100
    assert ks.symbols[0].size == 0x20
    assert ks.symbols[1].name == "gl_hw_info_probe"


def test_analyze_arm32_function_decodes_bl_and_movw_movt_strings() -> None:
    """ARM32 analyzer resolves BL call targets and MOVW/MOVT string pointers."""
    rel_base = 0xB0008000
    buf = bytearray(0x400)
    str_off = 0x200
    str_va = rel_base + str_off
    buf[str_off : str_off + 11] = b"gl-hw-info\x00"

    fn_off = 0x100
    fn_va = rel_base + fn_off
    callee_va = rel_base + 0x180

    insns = [
        _encode_arm_movw(0, str_va & 0xFFFF),
        _encode_arm_movt(0, (str_va >> 16) & 0xFFFF),
        _encode_arm_bl(fn_va + 8, callee_va),
    ]
    for idx, insn in enumerate(insns):
        struct.pack_into("<I", buf, fn_off + idx * 4, insn)

    sym = KernelSymbol(
        vaddr=fn_va, file_offset=fn_off, size=12, sym_type="T", name="proc_init_gl_hw_info"
    )
    info = analyze_arm32_function(bytes(buf), sym, rel_base, {callee_va: "proc_mkdir"})
    assert info["callees"] == ["proc_mkdir"]
    assert info["strings"] == ["gl-hw-info"]


def test_slice_driver_symbols_includes_range_and_extras() -> None:
    """slice_driver_symbols extracts contiguous driver object plus init symbols."""
    syms = [
        KernelSymbol(0x100, 0x100, 16, "t", "unrelated"),
        KernelSymbol(0x110, 0x110, 16, "t", "proc_open"),
        KernelSymbol(0x120, 0x120, 32, "T", "make_factory_data"),
        KernelSymbol(0x140, 0x140, 64, "t", "gl_hw_info_probe"),
        KernelSymbol(0x180, 0x180, 16, "t", "sound_devnode"),
        KernelSymbol(0x900, 0x900, 32, "t", "gl_hw_info_init"),
    ]
    sliced = slice_driver_symbols(
        syms, "proc_open", "gl_hw_info_probe", extra_names=("gl_hw_info_init",)
    )
    assert [s.name for s in sliced] == [
        "proc_open",
        "make_factory_data",
        "gl_hw_info_probe",
        "gl_hw_info_init",
    ]


def test_extract_i2c_registers_and_modes_and_sysfs() -> None:
    """Verify I2C register, supported_modes, and sysfs attribute extractors."""
    rel_base = 0xB0008000
    buf = bytearray(0x600)

    # Function at 0x100 calling i2c_wr (0x180) with r1=0x80ee and i2c_rd (0x190) with r1=0xa000
    fn_va = rel_base + 0x100
    wr_va = rel_base + 0x180
    rd_va = rel_base + 0x190
    insns = [
        _encode_arm_movw(1, 0x80EE),
        _encode_arm_bl(fn_va + 4, wr_va),
        0xE3A01CA0,  # MOV r1, #0xa000 (0xa0 ROR 24)
        _encode_arm_bl(fn_va + 12, rd_va),
    ]
    for i, insn in enumerate(insns):
        struct.pack_into("<I", buf, 0x100 + i * 4, insn)

    sym = KernelSymbol(fn_va, 0x100, 16, "t", "lt6911c_probe")
    regs = extract_i2c_registers(
        bytes(buf), sym, rel_base, {wr_va: "i2c_wr.constprop.5", rd_va: "i2c_rd.constprop.6"}
    )
    assert regs == ["0x80ee", "0xa000"]

    # supported_modes table at 0x200
    struct.pack_into("<7I", buf, 0x200, 3840, 2160, 10000, 300000, 4400, 2250, 0)
    struct.pack_into("<7I", buf, 0x200 + 28, 1920, 1080, 10000, 600000, 2200, 1125, 0)
    modes = extract_lt6911c_supported_modes(bytes(buf))
    assert len(modes) == 2
    assert modes[0]["width"] == 3840 and modes[0]["fps"] == 30
    assert modes[1]["width"] == 1920 and modes[1]["fps"] == 60

    # struct device_attribute at 0x300 pointing to "resolution" (0x340) + show_resolution_info
    buf[0x340:0x34B] = b"resolution\x00"
    show_va = rel_base + 0x400
    struct.pack_into("<IH2xII", buf, 0x300, rel_base + 0x340, 0o444, show_va, 0)
    show_sym = KernelSymbol(show_va, 0x400, 16, "t", "show_resolution_info")
    attrs = extract_sysfs_attributes(bytes(buf), [show_sym], rel_base, {show_va: show_sym.name})
    assert attrs == [
        {"name": "resolution", "mode": "0o444", "show": "show_resolution_info", "store": "NULL"}
    ]
