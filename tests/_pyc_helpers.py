"""Shared synthetic CPython 3.12 `.pyc` (marshal v4) builder for unit tests."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from lib.pyc_reader import PycCode

_SHORT_TUPLE_MAX = 256


def _marshal_code(obj: PycCode) -> bytes:
    """Serialize a PycCode dataclass into CPython 3.12 marshal v4 bytes."""
    return (
        b"c"
        + struct.pack("<iiiii", 0, 0, 0, 8, 0)
        + marshal_obj(obj.code)
        + marshal_obj(obj.consts)
        + marshal_obj(obj.names)
        + marshal_obj(obj.varnames)
        + marshal_obj(b"")  # localspluskinds
        + marshal_obj(obj.filename)
        + marshal_obj(obj.name)
        + marshal_obj(obj.qualname)
        + struct.pack("<i", 1)  # firstlineno
        + marshal_obj(b"")  # linetable
        + marshal_obj(b"")  # exceptiontable
    )


def marshal_obj(obj: Any) -> bytes:
    """Serialize common Python objects into CPython 3.12 marshal v4 bytes."""
    out: bytes
    if obj is None:
        out = b"N"
    elif isinstance(obj, bool):
        out = b"T" if obj else b"F"
    elif isinstance(obj, int):
        out = b"i" + struct.pack("<i", obj)
    elif isinstance(obj, float):
        out = b"g" + struct.pack("<d", obj)
    elif isinstance(obj, bytes):
        out = b"s" + struct.pack("<I", len(obj)) + obj
    elif isinstance(obj, str):
        enc = obj.encode("utf-8")
        out = b"u" + struct.pack("<I", len(enc)) + enc
    elif isinstance(obj, tuple):
        items = b"".join(marshal_obj(x) for x in obj)
        prefix = (
            b")" + bytes([len(obj)])
            if len(obj) < _SHORT_TUPLE_MAX
            else b"(" + struct.pack("<I", len(obj))
        )
        out = prefix + items
    elif isinstance(obj, list):
        out = b"[" + struct.pack("<I", len(obj)) + b"".join(marshal_obj(x) for x in obj)
    elif isinstance(obj, dict):
        body = b"".join(marshal_obj(k) + marshal_obj(v) for k, v in obj.items())
        out = b"{" + body + b"0"
    elif isinstance(obj, PycCode):
        out = _marshal_code(obj)
    else:
        raise TypeError(f"Unsupported type: {type(obj)}")
    return out


def write_synthetic_pyc(path: Path, code: PycCode) -> Path:
    """Write a synthetic CPython 3.12 .pyc file with a 16-byte header."""
    header = struct.pack("<IIII", 3531, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + marshal_obj(code))
    return path
