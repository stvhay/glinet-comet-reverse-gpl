"""Tests for scripts/lib/pyc_reader.py (version-independent Python 3.12 marshal v4 reader)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
from lib.pyc_reader import (
    OP_EXTENDED_ARG,
    OP_LOAD_CONST,
    PycCode,
    _MarshalReader,
    decode_py312_instructions,
    read_pyc,
    walk_pyc_codes,
)

from tests._pyc_helpers import write_synthetic_pyc


def test_read_pyc_and_walk_nested_codes(tmp_path: Path) -> None:
    """read_pyc should parse nested PycCode objects and walk_pyc_codes traverses depth-first."""
    inner = PycCode(
        name="helper",
        qualname="Outer.helper",
        filename="mod.py",
        code=bytes([OP_LOAD_CONST, 0]),
        consts=(42, "hello", b"\x01\x02", None, True, False, 3.5),
        names=("foo",),
        varnames=("x",),
    )
    outer = PycCode(
        name="<module>",
        qualname="<module>",
        filename="mod.py",
        code=bytes([OP_LOAD_CONST, 0]),
        consts=(inner, {"k": [1, 2]}),
        names=("helper",),
        varnames=(),
    )
    pyc_file = write_synthetic_pyc(tmp_path / "mod.pyc", outer)
    parsed = read_pyc(pyc_file)

    assert parsed.name == "<module>"
    assert parsed.consts[1] == {"k": [1, 2]}

    walked = list(walk_pyc_codes(parsed))
    assert [c.name for c in walked] == ["<module>", "helper"]
    assert walked[1].consts == (42, "hello", b"\x01\x02", None, True, False, 3.5)
    assert walked[1].varnames == ("x",)


def test_marshal_reader_scalars_refs_and_containers() -> None:
    """_MarshalReader should handle longs, 64-bit ints, sets, complex, ascii, and refs."""
    # Ref flag (0x80 | ord('z')) for short ascii "hi", followed by ref 0 ('r' + u32(0))
    stream = b")" + bytes([9])
    stream += bytes([0x80 | ord("z"), 2]) + b"hi"  # ref 0 = "hi"
    stream += b"r" + struct.pack("<I", 0)  # ref 0 -> "hi"
    stream += b"I" + struct.pack("<q", 1 << 40)  # i64
    stream += b"l" + struct.pack("<iHH", 2, 1, 1)  # long: 1 + (1 << 15) = 32769
    stream += b"f" + bytes([3]) + b"1.5"  # ascii float
    stream += b"y" + struct.pack("<dd", 1.0, -2.0)  # complex
    stream += b"<" + struct.pack("<I", 1) + b"a" + struct.pack("<I", 1) + b"x"  # frozenset
    stream += b"S"  # StopIteration
    stream += b"."  # Ellipsis

    val = _MarshalReader(stream).read_object()
    assert val[0] == "hi"
    assert val[1] == "hi"
    assert val[2] == (1 << 40)
    assert val[3] == 32769
    assert val[4] == pytest.approx(1.5)
    assert val[5] == complex(1.0, -2.0)
    assert val[6] == frozenset({"x"})
    assert val[7] is StopIteration
    assert val[8] is Ellipsis


def test_decode_py312_instructions_with_extended_arg() -> None:
    """decode_py312_instructions should combine EXTENDED_ARG with following opcode."""
    raw = bytes([OP_EXTENDED_ARG, 0x01, OP_LOAD_CONST, 0x05, OP_LOAD_CONST, 0x02])
    decoded = decode_py312_instructions(raw)
    assert decoded == [(2, OP_LOAD_CONST, 0x0105), (4, OP_LOAD_CONST, 0x02)]


def test_read_pyc_errors(tmp_path: Path) -> None:
    """read_pyc should raise ValueError on short or non-code files, EOFError on truncated data."""
    short = tmp_path / "short.pyc"
    short.write_bytes(b"\x00" * 8)
    with pytest.raises(ValueError, match="too short"):
        read_pyc(short)

    non_code = tmp_path / "non_code.pyc"
    non_code.write_bytes(b"\x00" * 16 + b"N")
    with pytest.raises(ValueError, match="not a code object"):
        read_pyc(non_code)

    with pytest.raises(EOFError):
        _MarshalReader(b"i\x01\x02").read_object()

    with pytest.raises(ValueError, match="Unsupported marshal type tag"):
        _MarshalReader(b"?").read_object()
