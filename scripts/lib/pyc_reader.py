#!/usr/bin/env python3
"""Version-independent Python 3.12 `.pyc` (marshal v4) reader.

Parses `.pyc` files directly into plain Python dataclasses without invoking
CPython's ``marshal.loads()``, preventing cross-version ``CodeType`` bytecode
re-packing (e.g., Python 3.14 zeroing cache slots in Python 3.12 bytecode).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FLAG_REF = 0x80
PYC_HEADER_SIZE = 16

# CPython 3.12 bytecode opcodes used by static extractors
OP_PUSH_NULL = 2
OP_LOAD_CONST = 100
OP_LOAD_NAME = 101
OP_BUILD_TUPLE = 102
OP_BUILD_LIST = 103
OP_LOAD_ATTR = 106
OP_LOAD_GLOBAL = 116
OP_LOAD_FAST = 124
OP_MAKE_FUNCTION = 132
OP_EXTENDED_ARG = 144
OP_LIST_EXTEND = 162
OP_CALL = 171
OP_KW_NAMES = 172


@dataclass(frozen=True)
class PycCode:
    """Plain representation of a marshalled Python 3.12 code object."""

    name: str
    qualname: str
    filename: str
    code: bytes
    consts: tuple[Any, ...]
    names: tuple[str, ...]
    varnames: tuple[str, ...]


class _MarshalReader:
    """Minimal safe reader for CPython marshal v4 streams."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._refs: list[Any] = []

    def _read(self, n: int) -> bytes:
        end = self._pos + n
        if end > len(self._data):
            raise EOFError(f"Unexpected EOF at offset {self._pos} (need {n} bytes)")
        chunk = self._data[self._pos : end]
        self._pos = end
        return chunk

    def _u8(self) -> int:
        return self._read(1)[0]

    def _i32(self) -> int:
        val: int = struct.unpack("<i", self._read(4))[0]
        return val

    def _u32(self) -> int:
        val: int = struct.unpack("<I", self._read(4))[0]
        return val

    def _i64(self) -> int:
        val: int = struct.unpack("<q", self._read(8))[0]
        return val

    def _read_long(self) -> int:
        n = self._i32()
        sign = -1 if n < 0 else 1
        size = abs(n)
        total = 0
        for i in range(size):
            digit = struct.unpack("<H", self._read(2))[0]
            total |= digit << (15 * i)
        return sign * total

    def _read_sequence(self, count: int) -> list[Any]:
        return [self.read_object() for _ in range(count)]

    def _read_code(self, ref_idx: int | None) -> PycCode:
        # CPython 3.12 marshal code object field order:
        # argcount, posonlyargcount, kwonlyargcount, stacksize, flags (5 x i32),
        # code, consts, names, localsplusnames, localspluskinds,
        # filename, name, qualname, firstlineno (i32), linetable, exceptiontable
        _argcount = self._i32()
        _posonly = self._i32()
        _kwonly = self._i32()
        _stacksize = self._i32()
        _flags = self._i32()
        code_bytes = self.read_object()
        consts = self.read_object()
        names = self.read_object()
        localsplusnames = self.read_object()
        _localspluskinds = self.read_object()
        filename = self.read_object()
        name = self.read_object()
        qualname = self.read_object()
        _firstlineno = self._i32()
        _linetable = self.read_object()
        _exceptiontable = self.read_object()

        obj = PycCode(
            name=str(name),
            qualname=str(qualname),
            filename=str(filename),
            code=bytes(code_bytes) if isinstance(code_bytes, (bytes, bytearray)) else b"",
            consts=tuple(consts) if isinstance(consts, (tuple, list)) else (),
            names=tuple(str(x) for x in names) if isinstance(names, (tuple, list)) else (),
            varnames=(
                tuple(str(x) for x in localsplusnames)
                if isinstance(localsplusnames, (tuple, list))
                else ()
            ),
        )
        if ref_idx is not None:
            self._refs[ref_idx] = obj
        return obj

    def _read_container(self, tag: str, ref_idx: int | None) -> Any:
        if tag == ")":
            size = self._u8()
            val: Any = tuple(self._read_sequence(size))
        elif tag == "(":
            val = tuple(self._read_sequence(self._u32()))
        elif tag == "[":
            val = self._read_sequence(self._u32())
        elif tag in ("<", ">"):
            val = frozenset(self._read_sequence(self._u32()))
        else:  # dict "{"
            val = {}
            while True:
                k = self.read_object()
                if k is _NULL_SENTINEL:
                    break
                val[k] = self.read_object()
        if ref_idx is not None:
            self._refs[ref_idx] = val
        return val

    def _read_scalar(self, tag: str, ref_idx: int | None) -> Any:
        val: Any
        if tag == "i":
            val = self._i32()
        elif tag == "I":
            val = self._i64()
        elif tag == "l":
            val = self._read_long()
        elif tag == "g":
            val = struct.unpack("<d", self._read(8))[0]
        elif tag == "f":
            val = float(self._read(self._u8()).decode("ascii"))
        elif tag == "y":
            re_v, im_v = struct.unpack("<dd", self._read(16))
            val = complex(re_v, im_v)
        elif tag == "s":
            val = self._read(self._u32())
        elif tag in ("t", "u"):
            val = self._read(self._u32()).decode("utf-8", errors="replace")
        elif tag in ("a", "A"):
            val = self._read(self._u32()).decode("ascii", errors="replace")
        elif tag in ("z", "Z"):
            val = self._read(self._u8()).decode("ascii", errors="replace")
        else:
            raise ValueError(f"Unsupported marshal type tag: {tag!r} at pos {self._pos - 1}")
        if ref_idx is not None:
            self._refs[ref_idx] = val
        return val

    def read_object(self) -> Any:
        """Read the next marshalled object from the stream."""
        raw_tag = self._u8()
        has_ref = bool(raw_tag & FLAG_REF)
        tag = chr(raw_tag & ~FLAG_REF)

        if tag in _SIMPLE_TAGS:
            return _SIMPLE_TAGS[tag]
        if tag == "r":
            return self._refs[self._u32()]

        ref_idx: int | None = None
        if has_ref:
            ref_idx = len(self._refs)
            self._refs.append(None)

        if tag == "c":
            return self._read_code(ref_idx)
        if tag in ("(", ")", "[", "{", "<", ">"):
            return self._read_container(tag, ref_idx)
        return self._read_scalar(tag, ref_idx)


_NULL_SENTINEL = object()
_SIMPLE_TAGS: dict[str, Any] = {
    "0": _NULL_SENTINEL,
    "N": None,
    "F": False,
    "T": True,
    "S": StopIteration,
    ".": Ellipsis,
}


def read_pyc(path: Path) -> PycCode:
    """Parse a Python 3.12 `.pyc` file and return its top-level PycCode object."""
    raw = path.read_bytes()
    if len(raw) <= PYC_HEADER_SIZE:
        raise ValueError(f"File too short to be a .pyc: {path}")
    reader = _MarshalReader(raw[PYC_HEADER_SIZE:])
    obj = reader.read_object()
    if not isinstance(obj, PycCode):
        raise ValueError(f"Top-level object in {path} is not a code object")
    return obj


def walk_pyc_codes(code: PycCode) -> Iterator[PycCode]:
    """Yield *code* and all nested PycCode objects depth-first."""
    yield code
    for const in code.consts:
        if isinstance(const, PycCode):
            yield from walk_pyc_codes(const)


def decode_py312_instructions(code_bytes: bytes) -> list[tuple[int, int, int]]:
    """Decode raw CPython 3.12 bytecode into (offset, opcode, arg) tuples, skipping CACHE words."""
    instructions: list[tuple[int, int, int]] = []
    ext = 0
    for offset in range(0, len(code_bytes) - 1, 2):
        op = code_bytes[offset]
        arg = (ext << 8) | code_bytes[offset + 1]
        if op == 0 and ext == 0:  # CPython 3.12 inline CACHE slot
            continue
        if op == OP_EXTENDED_ARG:
            ext = arg
            continue
        ext = 0
        instructions.append((offset, op, arg))
    return instructions
