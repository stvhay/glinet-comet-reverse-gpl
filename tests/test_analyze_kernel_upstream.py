"""Tests for scripts/analyze_kernel_upstream.py."""

import struct
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from analyze_kernel_upstream import (
    LZ4_LEGACY_MAGIC,
    decompress_lz4_block,
    decompress_lz4_zimage,
    diff_dts_semantics,
    extract_kernel_banner,
    parse_dts_nodes,
    probe_compiled_drivers,
)


class TestLZ4Decompression:
    """Test pure-Python LZ4 block and ARM zImage decompression."""

    def test_decompress_literal_only_block(self) -> None:
        payload = b"HelloKernel"
        # token: lit_len=11 (0xB0), match_len=0
        block = bytes([len(payload) << 4]) + payload
        assert decompress_lz4_block(block) == payload

    def test_decompress_block_with_backreference(self) -> None:
        # Literals "ABCD" (4 bytes), then copy 4 bytes from offset 4 -> "ABCDABCD"
        block = bytes([0x40]) + b"ABCD" + struct.pack("<H", 4)
        assert decompress_lz4_block(block) == b"ABCDABCD"

    def test_decompress_zimage_extracts_payload(self) -> None:
        payload = b"Linux version 4.19.111 (test@host) #1 SMP PREEMPT"
        # Build 1 literal-only LZ4 block (extended length since len > 15)
        lit_len = len(payload)
        block = bytes([0xF0, lit_len - 15]) + payload
        zimage = b"\x00" * 64 + LZ4_LEGACY_MAGIC + struct.pack("<I", len(block)) + block

        vmlinux, offset = decompress_lz4_zimage(zimage)
        assert offset == 64
        assert vmlinux == payload
        assert extract_kernel_banner(vmlinux) == payload.decode("ascii")

    def test_decompress_zimage_missing_magic_raises(self) -> None:
        with pytest.raises(ValueError, match="LZ4-legacy magic"):
            decompress_lz4_zimage(b"not a zimage")


class TestDTSSemanticDiff:
    """Test DTS parsing and phandle-invariant semantic diffing."""

    def test_parse_dts_nodes_ignores_phandles(self) -> None:
        dts = """\
/dts-v1/;
/ {
    model = "Board";
    rkcif_mipi_lvds {
        status = "okay";
        phandle = <0x19>;
        clocks = <0x02 0x10>;
    };
};
"""
        nodes = parse_dts_nodes(dts)
        assert nodes["/"]["model"] == '"Board"'
        assert nodes["/rkcif_mipi_lvds"]["status"] == '"okay"'
        assert "phandle" not in nodes["/rkcif_mipi_lvds"]

    def test_diff_dts_semantics_skips_phandle_refs_and_catches_status(self) -> None:
        shipped = """\
/dts-v1/;
/ {
    rkcif_mipi_lvds {
        status = "okay";
        clocks = <0x02 0x10>;
        avdd-supply = <0x1f>;
    };
    only_shipped_node {
        status = "okay";
    };
};
"""
        upstream = """\
/dts-v1/;
/ {
    rkcif_mipi_lvds {
        status = "disabled";
        clocks = <0x99 0x10>;
        avdd-supply = <0xaa>;
    };
    only_upstream_node {
        status = "okay";
    };
};
"""
        s_cnt, u_cnt, only_s, only_u, diffs = diff_dts_semantics(shipped, upstream)
        assert s_cnt == 3
        assert u_cnt == 3
        assert only_s == ["/only_shipped_node"]
        assert only_u == ["/only_upstream_node"]
        assert len(diffs) == 1
        assert diffs[0].node_path == "/rkcif_mipi_lvds"
        assert diffs[0].property_name == "status"
        assert diffs[0].shipped_value == '"okay"'
        assert diffs[0].upstream_value == '"disabled"'


class TestProbeCompiledDrivers:
    """Test compiled-in driver presence checking against a git kernel tree."""

    def test_detects_missing_driver_when_only_in_dts(self, tmp_path: Path) -> None:
        repo = tmp_path / "kernel"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)

        # Put marker in DTS only (not in .c/.h) -> driver source is missing!
        dts_dir = repo / "arch" / "arm" / "boot" / "dts"
        dts_dir.mkdir(parents=True)
        (dts_dir / "board.dts").write_text('compatible = "lontium, lt6911";\n')
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

        fake_vmlinux = b"\x00lontium, lt6911\x00lt6911c_parse_of\x00gl-hw-info\x00"
        missing = probe_compiled_drivers(fake_vmlinux, repo)
        names = {m.driver for m in missing}
        assert names == {"lt6911c", "gl_hw_info"}

    def test_does_not_flag_driver_present_in_c_source(self, tmp_path: Path) -> None:
        repo = tmp_path / "kernel"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)

        drv = repo / "drivers" / "media" / "i2c"
        drv.mkdir(parents=True)
        (drv / "lt6911c.c").write_text('static const char *c = "lontium, lt6911";\n')
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

        fake_vmlinux = b"\x00lontium, lt6911\x00"
        missing = probe_compiled_drivers(fake_vmlinux, repo)
        assert missing == []
