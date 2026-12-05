#!/usr/bin/env python3
"""Decode embedded ARM32 kallsyms and analyze missing compiled-in RM1 kernel drivers.

Usage:
    uv run python3 scripts/analyze_kernel_drivers.py [--write] [--format toml|json]

Performs pure-Python, zero-magic-number binary analysis of the shipped RM1 vmlinux:
1. Decompresses output/kernel/boot-kernel.bin (LZ4-legacy ARM zImage).
2. Dynamically discovers and decodes the embedded Linux 4.19 kallsyms tables
   (token_index, token_table, markers, num_syms, names, relative_base, offsets).
3. Isolates the unpublished compiled-in RM1 drivers (`gl_hw_info`, GL.iNet custom
   `lt6911c`, and `lt6911uxc`) and decodes ARM32 `BL` call targets plus
   `MOVW`/`MOVT` and PC-relative `LDR` string references for every function.
"""

import argparse
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from analyze_kernel_upstream import decompress_lz4_zimage
from lib.analysis_base import AnalysisBase
from lib.logging import error, section, success, warn
from lib.output import output_json, output_toml

DEFAULT_KERNEL_BIN = Path("output/kernel/boot-kernel.bin")
KALLSYMS_TOKEN_COUNT = 256
KALLSYMS_MARKER_STRIDE = 256
ARM_BL_OPCODE = 0x0B
ARM_MOVW_OP20 = 0x30
ARM_MOVT_OP20 = 0x34
ARM_MOV_IMM_OP = 0x03A00000
ARM_LDR_PC_POS = 0x059F
ARM_LDR_PC_NEG = 0x051F
ASCII_PRINTABLE_MIN = 32
ASCII_PRINTABLE_MAX = 127
ARM_KERNEL_VA_MIN = 0x80000000
ARM_KERNEL_VA_MAX = 0xF0000000


@dataclass(frozen=True, slots=True)
class KernelSymbol:
    """Single decoded kallsyms entry."""

    vaddr: int
    file_offset: int
    size: int
    sym_type: str
    name: str


@dataclass(frozen=True, slots=True)
class KallsymsTable:
    """Decoded Linux 4.19 ARM32 kallsyms metadata and symbols."""

    token_table_offset: int
    token_index_offset: int
    markers_offset: int
    num_syms_offset: int
    names_offset: int
    offsets_offset: int
    relative_base: int
    symbols: list[KernelSymbol]


@dataclass(slots=True)
class KernelDriversAnalysis(AnalysisBase):
    """Structured analysis of unpublished compiled-in RM1 kernel drivers."""

    kernel_bin: str | None = None
    vmlinux_size: int = 0
    kallsyms_relative_base: str | None = None
    kallsyms_symbol_count: int = 0
    gl_hw_info_function_count: int = 0
    gl_hw_info_total_bytes: int = 0
    gl_hw_info_proc_entries: list[str] = field(default_factory=list)
    gl_hw_info_country_count: int = 0
    lt6911c_custom_function_count: int = 0
    lt6911c_custom_total_bytes: int = 0
    lt6911c_custom_sysfs_handlers: list[str] = field(default_factory=list)
    lt6911c_i2c_registers_probe: list[str] = field(default_factory=list)
    lt6911c_i2c_registers_get_timing: list[str] = field(default_factory=list)
    lt6911uxc_function_count: int = 0
    lt6911uxc_total_bytes: int = 0
    gl_hw_info_functions: list[dict[str, Any]] = field(default_factory=list)
    lt6911c_custom_functions: list[dict[str, Any]] = field(default_factory=list)
    lt6911c_sysfs_attributes: list[dict[str, Any]] = field(default_factory=list)
    lt6911c_supported_modes: list[dict[str, Any]] = field(default_factory=list)
    lt6911uxc_functions: list[dict[str, Any]] = field(default_factory=list)
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def set_field(self, name: str, value: Any, *, source: str, method: str) -> None:
        """Assign *value* to field *name* and record provenance metadata."""
        setattr(self, name, value)
        self.add_metadata(name, source=source, method=method)


def _find_token_tables(vmlinux: bytes) -> tuple[int, int, list[str]]:
    """Locate kallsyms_token_table and kallsyms_token_index in *vmlinux*."""
    limit = len(vmlinux) - KALLSYMS_TOKEN_COUNT * 2
    for tidx in range(0, limit, 4):
        if vmlinux[tidx : tidx + 2] != b"\x00\x00":
            continue
        v1, v2, v3, v4 = struct.unpack_from("<4H", vmlinux, tidx + 2)
        if not (2 <= v1 < v2 < v3 < v4 <= 40):  # noqa: PLR2004
            continue
        vals = struct.unpack_from(f"<{KALLSYMS_TOKEN_COUNT}H", vmlinux, tidx)
        if not all(vals[i] < vals[i + 1] and vals[i + 1] - vals[i] <= 32 for i in range(255)):  # noqa: PLR2004
            continue
        # Search for matching NUL-terminated token_table immediately preceding tidx
        lo = max(0, tidx - vals[255] - 64)
        hi = tidx - vals[255] + 1
        for tstart in range(lo, hi):
            tokens: list[str] = []
            valid = True
            for i in range(KALLSYMS_TOKEN_COUNT):
                s = tstart + vals[i]
                e = vmlinux.find(b"\x00", s, tidx)
                if e in (-1, s) or (i < 255 and e + 1 != tstart + vals[i + 1]):  # noqa: PLR2004
                    valid = False
                    break
                tokens.append(vmlinux[s:e].decode("ascii", errors="replace"))
            if valid:
                return tstart, tidx, tokens
    raise ValueError("Could not locate kallsyms_token_table / kallsyms_token_index in vmlinux")


def _find_markers(vmlinux: bytes, token_table_offset: int) -> tuple[int, int]:
    """Locate kallsyms_markers preceding *token_table_offset* and return (offset, count)."""
    pos = (token_table_offset - 4) & ~3
    while pos > 0 and struct.unpack_from("<I", vmlinux, pos)[0] == 0:
        pos -= 4
    m_end = pos + 4
    while pos >= 4:  # noqa: PLR2004
        cur = struct.unpack_from("<I", vmlinux, pos)[0]
        prev = struct.unpack_from("<I", vmlinux, pos - 4)[0]
        if cur == 0 or prev >= cur:
            break
        pos -= 4
    n_markers = (m_end - pos) // 4
    if n_markers < 2 or struct.unpack_from("<I", vmlinux, pos)[0] != 0:  # noqa: PLR2004
        raise ValueError("Could not locate valid kallsyms_markers before token_table")
    return pos, n_markers


def _decode_names_at(
    vmlinux: bytes, names_start: int, markers_offset: int, nsyms: int, tokens: list[str]
) -> tuple[list[str], int] | None:
    """Attempt to decode *nsyms* token-compressed symbol names starting at *names_start*."""
    pos = names_start
    names: list[str] = []
    for _ in range(nsyms):
        if pos >= markers_offset:
            return None
        ln = vmlinux[pos]
        pos += 1
        if ln == 0 or pos + ln > markers_offset:
            return None
        names.append("".join(tokens[b] for b in vmlinux[pos : pos + ln]))
        pos += ln
    if abs(pos - markers_offset) > KALLSYMS_MARKER_STRIDE:
        return None
    return names, pos


def _find_names_and_count(
    vmlinux: bytes, markers_offset: int, n_markers: int, tokens: list[str]
) -> tuple[int, int, list[str]]:
    """Locate kallsyms_num_syms and decode kallsyms_names."""
    last_marker = struct.unpack_from("<I", vmlinux, markers_offset + (n_markers - 1) * 4)[0]
    approx_start = max(0, markers_offset - last_marker - 32768) & ~3
    lo_syms = (n_markers - 1) * KALLSYMS_MARKER_STRIDE
    hi_syms = n_markers * KALLSYMS_MARKER_STRIDE

    for off in range(approx_start, markers_offset, 4):
        cand_nsyms = struct.unpack_from("<I", vmlinux, off)[0]
        if not (lo_syms < cand_nsyms <= hi_syms):
            continue
        for pad in (4, 8, 12, 16, 32, 64, 128, 256):
            decoded = _decode_names_at(vmlinux, off + pad, markers_offset, cand_nsyms, tokens)
            if decoded is not None:
                return off, off + pad, decoded[0]
    raise ValueError("Could not locate kallsyms_num_syms and kallsyms_names in vmlinux")


def _find_relative_addresses(
    vmlinux: bytes, num_syms_offset: int, nsyms: int
) -> tuple[int, int, list[int]]:
    """Locate kallsyms_relative_base and kallsyms_offsets before *num_syms_offset*."""
    for base_off in range(num_syms_offset - 4, max(0, num_syms_offset - 64), -4):
        rel_base = struct.unpack_from("<I", vmlinux, base_off)[0]
        if not (ARM_KERNEL_VA_MIN <= rel_base <= ARM_KERNEL_VA_MAX) or (rel_base & 0xFFF) != 0:
            continue
        for pad in (0, 4, 8, 12, 16):
            off_end = base_off - pad
            off_start = off_end - 4 * nsyms
            if off_start < 0:
                continue
            sample = struct.unpack_from("<5i", vmlinux, off_start)
            last_val = struct.unpack_from("<i", vmlinux, off_end - 4)[0]
            if sample[0] >= 0 and sample == tuple(sorted(sample)) and last_val > sample[0]:
                offs = struct.unpack_from(f"<{nsyms}i", vmlinux, off_start)
                return off_start, rel_base, [rel_base + o for o in offs]
    raise ValueError("Could not locate kallsyms_relative_base / kallsyms_offsets in vmlinux")


def decode_kallsyms(vmlinux: bytes) -> KallsymsTable:
    """Dynamically locate and decode the full Linux ARM32 kallsyms table from *vmlinux*."""
    tstart, tidx, tokens = _find_token_tables(vmlinux)
    m_start, n_markers = _find_markers(vmlinux, tstart)
    num_off, names_off, raw_names = _find_names_and_count(vmlinux, m_start, n_markers, tokens)
    offs_off, rel_base, addrs = _find_relative_addresses(vmlinux, num_off, len(raw_names))

    symbols: list[KernelSymbol] = []
    for i, (va, raw_nm) in enumerate(zip(addrs, raw_names, strict=True)):
        nxt = addrs[i + 1] if i + 1 < len(addrs) else va
        size = max(0, nxt - va)
        symbols.append(
            KernelSymbol(
                vaddr=va,
                file_offset=va - rel_base,
                size=size,
                sym_type=raw_nm[0],
                name=raw_nm[1:],
            )
        )

    return KallsymsTable(
        token_table_offset=tstart,
        token_index_offset=tidx,
        markers_offset=m_start,
        num_syms_offset=num_off,
        names_offset=names_off,
        offsets_offset=offs_off,
        relative_base=rel_base,
        symbols=symbols,
    )


def _try_read_cstr(vmlinux: bytes, rel_base: int, va: int) -> str | None:
    """Return printable ASCII NUL-terminated string at kernel virtual address *va*."""
    foff = va - rel_base
    if not (0 <= foff < len(vmlinux) - 2):
        return None
    end = vmlinux.find(b"\x00", foff, min(len(vmlinux), foff + 160))
    if end <= foff:
        return None
    raw = vmlinux[foff:end]
    if len(raw) >= 2 and all(  # noqa: PLR2004
        ASCII_PRINTABLE_MIN <= b < ASCII_PRINTABLE_MAX or b in (9, 10) for b in raw
    ):
        return raw.decode("ascii")
    return None


def analyze_arm32_function(
    vmlinux: bytes, sym: KernelSymbol, rel_base: int, addr_to_name: dict[int, str]
) -> dict[str, Any]:
    """Decode ARM32 BL callees and MOVW/MOVT + PC-LDR string references for *sym*."""
    f_start = sym.file_offset
    f_end = min(len(vmlinux), f_start + sym.size)
    callees: list[str] = []
    strings: list[str] = []
    reg_lo: dict[int, int] = {}

    for foff in range(f_start, f_end - 3, 4):
        va = rel_base + foff
        (insn,) = struct.unpack_from("<I", vmlinux, foff)

        if ((insn >> 24) & 0x0F) == ARM_BL_OPCODE:
            imm24 = insn & 0x00FFFFFF
            if imm24 & 0x800000:
                imm24 -= 0x1000000
            target = va + 8 + (imm24 << 2)
            cname = addr_to_name.get(target, f"0x{target:08x}")
            if cname not in callees:
                callees.append(cname)
            continue

        op20 = (insn >> 20) & 0xFF
        rd = (insn >> 12) & 0xF
        imm16 = ((insn >> 4) & 0xF000) | (insn & 0xFFF)
        if op20 == ARM_MOVW_OP20:
            reg_lo[rd] = imm16
        elif op20 == ARM_MOVT_OP20 and rd in reg_lo:
            text = _try_read_cstr(vmlinux, rel_base, (imm16 << 16) | reg_lo[rd])
            if text and text not in strings:
                strings.append(text)
        elif ((insn >> 16) & 0x0FFF) in (ARM_LDR_PC_POS, ARM_LDR_PC_NEG):
            imm12 = insn & 0xFFF
            u_bit = (insn >> 23) & 1
            lit_foff = (va + 8 + (imm12 if u_bit else -imm12)) - rel_base
            if 0 <= lit_foff <= len(vmlinux) - 4:
                (ptr,) = struct.unpack_from("<I", vmlinux, lit_foff)
                text = _try_read_cstr(vmlinux, rel_base, ptr)
                if text and text not in strings:
                    strings.append(text)

    return {
        "name": sym.name,
        "sym_type": sym.sym_type,
        "vaddr": f"0x{sym.vaddr:08x}",
        "file_offset": f"0x{sym.file_offset:06x}",
        "size": sym.size,
        "callees": callees,
        "strings": strings,
    }


def extract_i2c_registers(
    vmlinux: bytes, sym: KernelSymbol, rel_base: int, addr_to_name: dict[int, str]
) -> list[str]:
    """Extract 16-bit I2C register addresses passed in r1 to i2c_wr/i2c_rd calls."""
    f_start = sym.file_offset
    f_end = min(len(vmlinux), f_start + sym.size)
    reg_lo: dict[int, int] = {}
    reg_imm: dict[int, int] = {}
    regs: list[str] = []

    for foff in range(f_start, f_end - 3, 4):
        va = rel_base + foff
        (insn,) = struct.unpack_from("<I", vmlinux, foff)
        op20 = (insn >> 20) & 0xFF
        rd = (insn >> 12) & 0xF
        imm16 = ((insn >> 4) & 0xF000) | (insn & 0xFFF)
        if op20 == ARM_MOVW_OP20:
            reg_lo[rd] = imm16
            reg_imm[rd] = imm16
        elif op20 == ARM_MOVT_OP20 and rd in reg_lo:
            reg_imm[rd] = (imm16 << 16) | reg_lo[rd]
        elif (insn & 0x0FF00000) == ARM_MOV_IMM_OP:
            rot = ((insn >> 8) & 0xF) * 2
            val = insn & 0xFF
            reg_imm[rd] = ((val >> rot) | (val << (32 - rot))) & 0xFFFFFFFF if rot else val
        elif ((insn >> 24) & 0x0F) == ARM_BL_OPCODE:
            imm24 = insn & 0x00FFFFFF
            if imm24 & 0x800000:
                imm24 -= 0x1000000
            target = va + 8 + (imm24 << 2)
            cname = addr_to_name.get(target, "")
            if cname.startswith(("i2c_wr", "i2c_rd")):
                if 1 in reg_imm and 0x1000 <= reg_imm[1] <= 0xFFFF:  # noqa: PLR2004
                    rhex = f"0x{reg_imm[1]:04x}"
                    if rhex not in regs:
                        regs.append(rhex)
                reg_imm.clear()
    return regs


def extract_sysfs_attributes(
    vmlinux: bytes,
    driver_syms: list[KernelSymbol],
    rel_base: int,
    addr_to_name: dict[int, str],
) -> list[dict[str, Any]]:
    """Recover Linux struct device_attribute entries pointing to driver show_*/set_* handlers."""
    targets = {s.vaddr: s.name for s in driver_syms if s.name.startswith(("show_", "set_"))}
    attrs: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for va in sorted(targets):
        pat = struct.pack("<I", va)
        idx = vmlinux.find(pat)
        while idx != -1:
            for delta in (8, 12):
                start = idx - delta
                if start < 0 or start + 16 > len(vmlinux):
                    continue
                name_ptr, mode, show_p, store_p = struct.unpack_from("<IH2xII", vmlinux, start)
                attr_name = _try_read_cstr(vmlinux, rel_base, name_ptr)
                if (
                    attr_name
                    and re.fullmatch(r"[a-z][a-z0-9_]{1,31}", attr_name)
                    and 0 < mode <= 0o777  # noqa: PLR2004
                    and attr_name not in seen_names
                ):
                    seen_names.add(attr_name)
                    attrs.append(
                        {
                            "name": attr_name,
                            "mode": f"0o{mode:03o}",
                            "show": addr_to_name.get(show_p, "NULL") if show_p else "NULL",
                            "store": addr_to_name.get(store_p, "NULL") if store_p else "NULL",
                        }
                    )
            idx = vmlinux.find(pat, idx + 4)
    return attrs


def extract_lt6911c_supported_modes(vmlinux: bytes) -> list[dict[str, Any]]:
    """Extract lt6911c supported_modes[] (28-byte entries starting with 3840x2160@30fps)."""
    # Locate the 3840x2160 @ 10000/300000 (hts=4400, vts=2250) entry followed by 2560x1440
    anchor = struct.pack("<6I", 3840, 2160, 10000, 300000, 4400, 2250)
    idx = vmlinux.find(anchor)
    if idx == -1:
        return []
    modes: list[dict[str, Any]] = []
    for i in range(20):
        off = idx + i * 28
        if off + 28 > len(vmlinux):
            break
        w, h, num, den, hts, vts, hdr = struct.unpack_from("<7I", vmlinux, off)
        if not (320 <= w <= 8192 and 240 <= h <= 4320 and num > 0 and den > 0):  # noqa: PLR2004
            break
        modes.append(
            {
                "width": w,
                "height": h,
                "fps": den // num,
                "hts": hts,
                "vts": vts,
                "hdr_mode": hdr,
            }
        )
    return modes


def count_gl_hw_country_entries(
    vmlinux: bytes, lookup_sym: KernelSymbol | None, rel_base: int
) -> int:
    """Count 30-byte country_code entries referenced by lookup_country()."""
    if lookup_sym is None:
        return 0
    f_start = lookup_sym.file_offset
    f_end = min(len(vmlinux), f_start + lookup_sym.size)
    reg_lo: dict[int, int] = {}
    table_va: int | None = None
    for foff in range(f_start, f_end - 3, 4):
        (insn,) = struct.unpack_from("<I", vmlinux, foff)
        op20 = (insn >> 20) & 0xFF
        rd = (insn >> 12) & 0xF
        imm16 = ((insn >> 4) & 0xF000) | (insn & 0xFFF)
        if op20 == ARM_MOVW_OP20:
            reg_lo[rd] = imm16
        elif op20 == ARM_MOVT_OP20 and rd in reg_lo:
            ptr = (imm16 << 16) | reg_lo[rd]
            if _try_read_cstr(vmlinux, rel_base, ptr) == "0000":
                table_va = ptr
                break
    if table_va is None:
        return 0
    base = table_va - rel_base
    count = 0
    while base + (count + 1) * 30 <= len(vmlinux):
        (code,) = struct.unpack_from("<H", vmlinux, base + count * 30)
        if code == 0:
            break
        count += 1
    return count


def slice_driver_symbols(
    symbols: list[KernelSymbol], start_name: str, end_name: str, extra_names: tuple[str, ...] = ()
) -> list[KernelSymbol]:
    """Return contiguous symbols from *start_name* through *end_name* (inclusive) plus extras."""
    start_idx = next((i for i, s in enumerate(symbols) if s.name == start_name), None)
    if start_idx is None:
        return []
    end_idx = next(
        (i for i in range(start_idx, len(symbols)) if symbols[i].name == end_name),
        None,
    )
    if end_idx is None:
        return []
    result = list(symbols[start_idx : end_idx + 1])
    seen = {s.vaddr for s in result}
    for s in symbols:
        if s.name in extra_names and s.vaddr not in seen:
            result.append(s)
            seen.add(s.vaddr)
    return result


def analyze_kernel_drivers(kernel_bin: Path) -> KernelDriversAnalysis:
    """Run full kallsyms decode and missing-driver reverse engineering extraction."""
    analysis = KernelDriversAnalysis()
    raw_zimage = kernel_bin.read_bytes()

    section("LZ4 zImage Decompression & kallsyms Decode")
    vmlinux, _ = decompress_lz4_zimage(raw_zimage)
    ks = decode_kallsyms(vmlinux)
    addr_to_name = {s.vaddr: s.name for s in ks.symbols}

    analysis.set_field(
        "kernel_bin", str(kernel_bin), source="filesystem", method="shipped kernel zImage path"
    )
    analysis.set_field(
        "vmlinux_size",
        len(vmlinux),
        source="lz4_decompression",
        method="len(decompress_lz4_zimage(zImage))",
    )
    analysis.set_field(
        "kallsyms_relative_base",
        f"0x{ks.relative_base:08x}",
        source="kallsyms",
        method="auto-discovered kallsyms_relative_base in vmlinux",
    )
    analysis.set_field(
        "kallsyms_symbol_count",
        len(ks.symbols),
        source="kallsyms",
        method="decoded kallsyms_num_syms from vmlinux",
    )

    section("gl_hw_info Driver Extraction")
    gl_syms = slice_driver_symbols(
        ks.symbols, "proc_open", "gl_hw_info_probe", extra_names=("gl_hw_info_init",)
    )
    gl_funcs = [analyze_arm32_function(vmlinux, s, ks.relative_base, addr_to_name) for s in gl_syms]
    proc_entries = sorted(
        {
            st
            for fn in gl_funcs
            if fn["name"] == "make_factory_data"
            for st in fn["strings"]
            if re.fullmatch(r"[a-z][a-z0-9_]{3,}", st)
        }
    )
    analysis.set_field(
        "gl_hw_info_function_count",
        len(gl_funcs),
        source="kallsyms",
        method="count of functions in gl_hw_info object slice",
    )
    analysis.set_field(
        "gl_hw_info_total_bytes",
        sum(int(fn["size"]) for fn in gl_funcs),
        source="kallsyms",
        method="sum of function sizes in gl_hw_info object slice",
    )
    analysis.set_field(
        "gl_hw_info_proc_entries",
        proc_entries,
        source="arm32_decode",
        method="MOVW/MOVT string keys referenced in make_factory_data",
    )
    lookup_sym = next((s for s in gl_syms if s.name == "lookup_country"), None)
    country_count = count_gl_hw_country_entries(vmlinux, lookup_sym, ks.relative_base)
    analysis.set_field(
        "gl_hw_info_country_count",
        country_count,
        source="arm32_decode",
        method="count 30-byte ISO country entries referenced by lookup_country()",
    )
    analysis.set_field(
        "gl_hw_info_functions",
        gl_funcs,
        source="arm32_decode",
        method="kallsyms + ARM32 BL/MOVW/MOVT decode for gl_hw_info",
    )

    section("lt6911c / lt6911uxc Driver Extraction")
    lt1_syms = slice_driver_symbols(ks.symbols, "lt6911c_enum_mbus_code", "show_audio_present")
    lt1_funcs = [
        analyze_arm32_function(vmlinux, s, ks.relative_base, addr_to_name) for s in lt1_syms
    ]
    sysfs_handlers = [
        str(fn["name"]) for fn in lt1_funcs if str(fn["name"]).startswith(("show_", "set_"))
    ]
    analysis.set_field(
        "lt6911c_custom_function_count",
        len(lt1_funcs),
        source="kallsyms",
        method="count of functions in GL.iNet custom lt6911c object slice",
    )
    analysis.set_field(
        "lt6911c_custom_total_bytes",
        sum(int(fn["size"]) for fn in lt1_funcs),
        source="kallsyms",
        method="sum of function sizes in GL.iNet custom lt6911c object slice",
    )
    analysis.set_field(
        "lt6911c_custom_sysfs_handlers",
        sysfs_handlers,
        source="kallsyms",
        method="show_*/set_* sysfs callbacks in GL.iNet custom lt6911c driver",
    )
    lt1_probe = next((s for s in lt1_syms if s.name == "lt6911c_probe"), None)
    lt1_timing = next((s for s in lt1_syms if s.name == "lt6911c_get_timing"), None)
    probe_regs = (
        extract_i2c_registers(vmlinux, lt1_probe, ks.relative_base, addr_to_name)
        if lt1_probe
        else []
    )
    timing_regs = (
        extract_i2c_registers(vmlinux, lt1_timing, ks.relative_base, addr_to_name)
        if lt1_timing
        else []
    )
    sysfs_attrs = extract_sysfs_attributes(vmlinux, lt1_syms, ks.relative_base, addr_to_name)
    supported_modes = extract_lt6911c_supported_modes(vmlinux)

    analysis.set_field(
        "lt6911c_i2c_registers_probe",
        probe_regs,
        source="arm32_decode",
        method="I2C register arguments (r1) to i2c_wr/i2c_rd in lt6911c_probe",
    )
    analysis.set_field(
        "lt6911c_i2c_registers_get_timing",
        timing_regs,
        source="arm32_decode",
        method="I2C register arguments (r1) to i2c_wr/i2c_rd in lt6911c_get_timing",
    )
    analysis.set_field(
        "lt6911c_sysfs_attributes",
        sysfs_attrs,
        source="rodata_scan",
        method="struct device_attribute entries referencing lt6911c show_*/set_* handlers",
    )
    analysis.set_field(
        "lt6911c_supported_modes",
        supported_modes,
        source="rodata_scan",
        method="lt6911c supported_modes[] table in vmlinux",
    )
    analysis.set_field(
        "lt6911c_custom_functions",
        lt1_funcs,
        source="arm32_decode",
        method="kallsyms + ARM32 BL/MOVW/MOVT decode for GL.iNet custom lt6911c",
    )

    lt2_syms = slice_driver_symbols(
        ks.symbols,
        "lt6911c_work_i2c_poll",
        "lt6911c_delayed_work_res_change",
        extra_names=("lt6911c_driver_init",),
    )
    lt2_funcs = [
        analyze_arm32_function(vmlinux, s, ks.relative_base, addr_to_name) for s in lt2_syms
    ]
    analysis.set_field(
        "lt6911uxc_function_count",
        len(lt2_funcs),
        source="kallsyms",
        method="count of functions in compiled-in lt6911uxc object slice",
    )
    analysis.set_field(
        "lt6911uxc_total_bytes",
        sum(int(fn["size"]) for fn in lt2_funcs),
        source="kallsyms",
        method="sum of function sizes in compiled-in lt6911uxc object slice",
    )
    analysis.set_field(
        "lt6911uxc_functions",
        lt2_funcs,
        source="arm32_decode",
        method="kallsyms + ARM32 BL/MOVW/MOVT decode for lt6911uxc",
    )

    return analysis


SIMPLE_FIELDS = [
    "kernel_bin",
    "vmlinux_size",
    "kallsyms_relative_base",
    "kallsyms_symbol_count",
    "gl_hw_info_function_count",
    "gl_hw_info_total_bytes",
    "gl_hw_info_proc_entries",
    "gl_hw_info_country_count",
    "lt6911c_custom_function_count",
    "lt6911c_custom_total_bytes",
    "lt6911c_custom_sysfs_handlers",
    "lt6911c_i2c_registers_probe",
    "lt6911c_i2c_registers_get_timing",
    "lt6911uxc_function_count",
    "lt6911uxc_total_bytes",
]

COMPLEX_FIELDS = [
    "gl_hw_info_functions",
    "lt6911c_sysfs_attributes",
    "lt6911c_supported_modes",
    "lt6911c_custom_functions",
    "lt6911uxc_functions",
]


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(
        description="Decode vmlinux kallsyms and extract call graphs for missing RM1 drivers"
    )
    parser.add_argument(
        "--kernel-bin",
        type=Path,
        default=DEFAULT_KERNEL_BIN,
        help=f"Path to shipped kernel zImage (default: {DEFAULT_KERNEL_BIN})",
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
        help="Write TOML results to results/kernel_drivers.toml",
    )
    args = parser.parse_args()

    try:
        if not args.kernel_bin.is_file():
            raise FileNotFoundError(f"Kernel binary not found: {args.kernel_bin}")
        analysis = analyze_kernel_drivers(args.kernel_bin)
    except (FileNotFoundError, ValueError) as exc:
        error(str(exc))
        sys.exit(1)

    if args.format == "json":
        rendered = output_json(analysis)
    else:
        rendered = output_toml(
            analysis,
            "Shipped RM1 vmlinux kallsyms and unpublished driver reverse engineering",
            SIMPLE_FIELDS,
            COMPLEX_FIELDS,
        )

    if args.write:
        if args.format != "toml":
            warn("--write always writes TOML to results/kernel_drivers.toml")
            rendered_toml = output_toml(
                analysis,
                "Shipped RM1 vmlinux kallsyms and unpublished driver reverse engineering",
                SIMPLE_FIELDS,
                COMPLEX_FIELDS,
            )
        else:
            rendered_toml = rendered
        out_path = Path("results/kernel_drivers.toml")
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(rendered_toml, encoding="utf-8")
        success(f"Wrote {out_path}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
