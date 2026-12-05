"""Tests for scripts/analyze_rkfw.py."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import analyze_rkfw as mod
import pytest
import tomlkit


def _build_synthetic_rkfw(
    path: Path,
    *,
    signed_flag: bool = False,
    corrupt_md5: bool = False,
) -> Path:
    """Create a valid minimal synthetic RKFW + RKAF + PARM firmware image."""
    loader = b"BOOT" + b"\x00" * 28  # 32 bytes
    loader_off = 102
    img_off = loader_off + len(loader)

    # Embedded parameter.txt PARM block
    param_body = (
        b"FIRMWARE_VER: 8.1\n"
        b"MACHINE_MODEL: RM1\n"
        b"TYPE: GPT\n"
        b"CMDLINE: mtdparts=rk29xxnand:0x00002000@0x00004000(uboot),"
        b"0x00080000@0x00038000(rootfs),0x00000800@0x00318000(factory),"
        b"-@0x00318800(media:grow)\n"
        b"uuid:rootfs=614e0000-0000-4b53-8000-1d28000054a9\n"
    )
    parm_block = b"PARM" + struct.pack("<I", len(param_body)) + param_body + b"\x00\x00\x00\x00"

    # RKAF header (140 bytes) + 2 entries (224 bytes) -> pad to 0x200 where PARM sits
    param_rel_off = 0x200
    rkaf_hdr = bytearray(140)
    rkaf_hdr[0:4] = b"RKAF"
    rkaf_hdr[8:11] = b"RM1"
    rkaf_hdr[42:45] = b"007"
    rkaf_hdr[72:78] = b"RV1126"
    struct.pack_into("<I", rkaf_hdr, 136, 2)  # 2 entries

    def _make_entry(
        name: str, fname: str, nand_sz: int, pos: int, nand_addr: int, blk2k: int, bsz: int
    ) -> bytes:
        buf = bytearray(112)
        buf[0 : len(name)] = name.encode("ascii")
        buf[32 : 32 + len(fname)] = fname.encode("ascii")
        struct.pack_into("<IIIII", buf, 92, nand_sz, pos, nand_addr, blk2k, bsz)
        return bytes(buf)

    e0 = _make_entry(
        "parameter", "Image/parameter.txt", 0x4000, param_rel_off, 0x0, 1, len(parm_block)
    )
    e1 = _make_entry("rootfs", "Image/rootfs.img", 0x80000, 0x400, 0x38000, 2, 4096)

    rkaf_body = bytearray(rkaf_hdr + e0 + e1)
    rkaf_body.extend(b"\x00" * (param_rel_off - len(rkaf_body)))
    rkaf_body.extend(parm_block)
    struct.pack_into("<I", rkaf_body, 4, len(rkaf_body))

    # RKFW header (102 bytes)
    rkfw_hdr = bytearray(102)
    rkfw_hdr[0:4] = b"RKFW"
    struct.pack_into("<H", rkfw_hdr, 4, 102)
    struct.pack_into("<II", rkfw_hdr, 6, 0x08010000, 0x01060005)
    struct.pack_into("<HBBBBB", rkfw_hdr, 14, 2025, 11, 28, 15, 33, 40)
    struct.pack_into(
        "<IIIII",
        rkfw_hdr,
        21,
        0x31313236,
        loader_off,
        len(loader),
        img_off,
        len(rkaf_body),
    )
    rkfw_hdr[45] = 0x21 if signed_flag else 0x01

    payload = bytes(rkfw_hdr) + loader + bytes(rkaf_body)
    md5_hex = hashlib.md5(payload, usedforsecurity=False).hexdigest()
    if corrupt_md5:
        md5_hex = "0" * 32

    path.write_bytes(payload + md5_hex.encode("ascii"))
    return path


def test_analyze_rkfw_parses_headers_partitions_and_md5(tmp_path: Path) -> None:
    """analyze_rkfw should decode RKFW, RKAF, PARM GPT layout, and verify MD5."""
    img = _build_synthetic_rkfw(tmp_path / "test.img")
    sec_toml = tmp_path / "secure_boot.toml"
    sec_toml.write_text(
        'uboot_verification_strings = ["md5 : not support sign image."]\n'
        '[bootloader_signature]\nalgorithm = "sha256,rsa2048"\nkey_name = "dev"\n',
        encoding="utf-8",
    )

    res = mod.analyze_rkfw(img, secure_boot_toml=sec_toml)
    assert res.rkfw_magic == "RKFW"
    assert res.rkfw_header_size == 102
    assert res.build_timestamp == "2025-11-28T15:33:40"
    assert res.chip_id_hex == "0x31313236"
    assert res.chip_id_ascii == "1126"
    assert res.loader_magic == "BOOT"
    assert res.rkaf_magic == "RKAF"
    assert res.rkaf_model == "RM1"
    assert res.rkaf_machine_id == "007"
    assert res.rkaf_manufacturer == "RV1126"
    assert res.rkaf_entry_count == 2
    assert res.rkfw_signed_flag is False
    assert res.md5_verified is True
    assert res.parameter_partition_type == "GPT"
    assert res.parameter_rootfs_uuid == "614e0000-0000-4b53-8000-1d28000054a9"
    assert [p.name for p in res.gpt_partitions] == ["uboot", "rootfs", "factory", "media:grow"]
    assert res.gpt_partitions[2].size_mib == 1.0
    assert res.gpt_partitions[3].size_mib is None
    assert res.fit_signature_algorithm == "sha256,rsa2048"
    assert res.fit_key_name == "dev"
    assert res.uboot_rejects_signed_md5_ota is True


def test_analyze_rkfw_signed_and_corrupt_md5(tmp_path: Path) -> None:
    """Should report signed flag, MD5 mismatch, and post-MD5 vendor trailer accurately."""
    img = _build_synthetic_rkfw(tmp_path / "bad.img", signed_flag=True, corrupt_md5=True)
    res = mod.analyze_rkfw(img, secure_boot_toml=None, uboot_toml=None)
    assert res.rkfw_signed_flag is True
    assert res.md5_verified is False

    # Simulate GL.iNet's republished image with 64-byte post-MD5 trailer
    repub = _build_synthetic_rkfw(tmp_path / "repub.img")
    repub.write_bytes(repub.read_bytes() + b"\xaa" * 64)
    uboot_toml = tmp_path / "uboot.toml"
    uboot_toml.write_text(
        'supported_commands = ["md5 : not support sign image."]\n', encoding="utf-8"
    )
    res_repub = mod.analyze_rkfw(repub, secure_boot_toml=None, uboot_toml=uboot_toml)
    assert res_repub.md5_verified is True
    assert res_repub.post_md5_trailer_bytes == 64
    assert res_repub.uboot_rejects_signed_md5_ota is True
    assert "uboot_rejects_signed_md5_ota = true" in mod.build_toml(res_repub)


def test_analyze_rkfw_errors(tmp_path: Path) -> None:
    """Should raise FileNotFoundError or ValueError for invalid inputs."""
    with pytest.raises(FileNotFoundError):
        mod.analyze_rkfw(tmp_path / "missing.img", secure_boot_toml=None)

    tiny = tmp_path / "tiny.img"
    tiny.write_bytes(b"RKFW")
    with pytest.raises(ValueError, match="too small"):
        mod.analyze_rkfw(tiny, secure_boot_toml=None)

    bad_magic = tmp_path / "bad_magic.img"
    bad_magic.write_bytes(b"XXXX" + b"\x00" * 100)
    with pytest.raises(ValueError, match="Invalid RKFW magic"):
        mod.analyze_rkfw(bad_magic, secure_boot_toml=None)


def test_build_toml_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """build_toml should be deterministic and CLI should write TOML and JSON."""
    img = _build_synthetic_rkfw(tmp_path / "fw.img")
    res = mod.analyze_rkfw(img, secure_boot_toml=None)
    t1 = mod.build_toml(res)
    t2 = mod.build_toml(res)
    assert t1 == t2

    parsed = tomlkit.loads(t1)
    assert parsed["chip_id_ascii"] == "1126"
    assert parsed["md5_verified"] is True
    assert parsed["gpt_partition_count"] == 4

    out_path = tmp_path / "rkfw.toml"
    rc = mod.main(
        [
            "--firmware",
            str(img),
            "--secure-boot-toml",
            str(tmp_path / "none.toml"),
            "--write",
            "--output",
            str(out_path),
        ]
    )
    assert rc == 0
    assert out_path.exists()

    rc = mod.main(
        [
            "--firmware",
            str(img),
            "--secure-boot-toml",
            str(tmp_path / "none.toml"),
            "--format",
            "json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["rkaf_model"] == "RM1"
