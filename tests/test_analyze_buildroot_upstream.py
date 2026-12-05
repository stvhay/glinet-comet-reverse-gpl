"""Unit tests for scripts/analyze_buildroot_upstream.py."""

import struct
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from analyze_buildroot_upstream import (
    ELF32_SHDR_FMT,
    ELF32_SYM_FMT,
    ELF_MAGIC,
    SHT_SYMTAB,
    analyze_buildroot_upstream,
    audit_copyleft_packages,
    audit_ustreamer,
    diff_kconfigs,
    expand_buildroot_defconfig,
    extract_ffmpeg_configure_flags,
    parse_buildroot_package_version,
    parse_kconfig,
    read_elf32_string_symbol,
    scan_embedded_buildroot_dirs,
)


def _build_minimal_elf32_with_string_sym(symbol_name: str, string_value: str) -> bytes:
    """Construct a minimal valid ELF32 LE binary containing a global char* symbol."""
    # Layout:
    # 0x000..0x034: ELF header (52 bytes)
    # 0x040..0x060: .rodata (vaddr=0x10040) -> string_value + NUL
    # 0x080..0x084: .data   (vaddr=0x20080) -> pointer (0x10040) to string_value
    # 0x090..0x0c0: .strtab -> "\0<symbol_name>\0"
    # 0x0c0..0x0e0: .symtab -> null sym + target sym (16 bytes each)
    # 0x100..0x1c8: 5 section headers (40 bytes each): NULL, .rodata, .data, .strtab, .symtab
    buf = bytearray(0x200)

    # ELF32 header
    buf[0:4] = ELF_MAGIC
    buf[4] = 1  # ELFCLASS32
    buf[5] = 1  # ELFDATA2LSB
    buf[6] = 1  # EV_CURRENT
    struct.pack_into("<I", buf, 32, 0x100)  # e_shoff
    struct.pack_into("<HHH", buf, 46, 40, 5, 0)  # e_shentsize, e_shnum, e_shstrndx

    # .rodata
    rodata = string_value.encode("ascii") + b"\x00"
    buf[0x40 : 0x40 + len(rodata)] = rodata

    # .data pointer -> 0x10040
    struct.pack_into("<I", buf, 0x80, 0x10040)

    # .strtab
    strtab = b"\x00" + symbol_name.encode("ascii") + b"\x00"
    buf[0x90 : 0x90 + len(strtab)] = strtab

    # .symtab (entry 0 = null, entry 1 = symbol_name at vaddr 0x20080)
    struct.pack_into(ELF32_SYM_FMT, buf, 0xC0 + 16, 1, 0x20080, 4, 0, 0, 2)

    # Section headers: (name, type, flags, addr, off, size, link, info, align, entsize)
    shdrs = [
        (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        (0, 1, 2, 0x10040, 0x40, len(rodata), 0, 0, 1, 0),  # .rodata
        (0, 1, 3, 0x20080, 0x80, 4, 0, 0, 4, 0),  # .data
        (0, 3, 0, 0, 0x90, len(strtab), 0, 0, 1, 0),  # .strtab (idx 3)
        (0, SHT_SYMTAB, 0, 0, 0xC0, 32, 3, 1, 4, 16),  # .symtab (link=3)
    ]
    for i, sh in enumerate(shdrs):
        struct.pack_into(ELF32_SHDR_FMT, buf, 0x100 + i * 40, *sh)

    return bytes(buf)


def test_expand_buildroot_defconfig_follows_includes_and_unsets(tmp_path: Path) -> None:
    """Defconfig expansion resolves #include fragments and applies later unsets."""
    inc_dir = tmp_path / "configs" / "rockchip"
    inc_dir.mkdir(parents=True)
    (inc_dir / "base.config").write_text(
        'BR2_PACKAGE_COREUTILS=y\nBR2_PACKAGE_LINUX_TOOLS_PERF=y\nBR2_PACKAGE_BUSYBOX_CONFIG="bb.cfg"\n',
        encoding="utf-8",
    )
    defcfg = tmp_path / "configs" / "rm1_defconfig"
    defcfg.write_text(
        '#include "base.config"\n'
        "BR2_PACKAGE_CONNMAN=y\n"
        "# BR2_PACKAGE_LINUX_TOOLS_PERF is not set\n",
        encoding="utf-8",
    )

    expanded = expand_buildroot_defconfig(defcfg, inc_dir)
    assert expanded["BR2_PACKAGE_COREUTILS"] == "y"
    assert expanded["BR2_PACKAGE_CONNMAN"] == "y"
    assert expanded["BR2_PACKAGE_LINUX_TOOLS_PERF"] is None
    assert expanded["BR2_PACKAGE_BUSYBOX_CONFIG"] == '"bb.cfg"'


def test_parse_and_diff_kconfigs() -> None:
    """Kconfig parser and differ detect exact matches and semantic differences."""
    cfg_a = "# comment\nCONFIG_FOO=y\n# CONFIG_BAR is not set\n"
    cfg_b = "CONFIG_FOO=y\n# CONFIG_BAR is not set\n"
    cfg_c = "CONFIG_FOO=y\nCONFIG_BAR=y\n"

    assert parse_kconfig(cfg_a) == {"CONFIG_FOO": "y", "CONFIG_BAR": "n"}
    assert diff_kconfigs(cfg_a, cfg_b) == []
    assert diff_kconfigs(cfg_a, cfg_c) == [("CONFIG_BAR", "n", "y")]


def test_read_elf32_string_symbol_extracts_version() -> None:
    """ELF32 symbol reader dereferences global char* version strings."""
    elf = _build_minimal_elf32_with_string_sym("janus_version_string", "1.3.1")
    assert read_elf32_string_symbol(elf, "janus_version_string") == "1.3.1"
    assert read_elf32_string_symbol(elf, "nonexistent_symbol") is None
    assert read_elf32_string_symbol(b"not an elf", "janus_version_string") is None


def test_extract_ffmpeg_configure_flags(tmp_path: Path) -> None:
    """FFmpeg configure extractor locates the embedded --enable-cross-compile string."""
    ff = tmp_path / "ffmpeg"
    ff.write_bytes(
        b"\x7fELF\x00noise\x00"
        b"--enable-cross-compile --disable-gpl --enable-version3 --enable-rkmpp\x00tail"
    )
    flags = extract_ffmpeg_configure_flags(ff)
    assert flags == "--enable-cross-compile --disable-gpl --enable-version3 --enable-rkmpp"


def test_scan_embedded_buildroot_dirs(tmp_path: Path) -> None:
    """ELF scanner recovers unique Buildroot build/<pkg-ver> paths and skips non-ELFs."""
    (tmp_path / "bin").mkdir()
    base_path = b"/workspaces/1126/1.7.1release1/buildroot/output/rockchip_rv1126_rv1109/build/"
    (tmp_path / "bin" / "app1").write_bytes(ELF_MAGIC + base_path + b"ustreamer/src.c\x00")
    (tmp_path / "bin" / "app2").write_bytes(ELF_MAGIC + base_path + b"htop-3.3.0/main.c\x00")
    (tmp_path / "bin" / "script.sh").write_text(
        "/workspaces/1126/1.7.1release1/buildroot/output/rockchip_rv1126_rv1109/build/ignored-1.0/x",
        encoding="utf-8",
    )

    assert scan_embedded_buildroot_dirs(tmp_path) == ["htop-3.3.0", "ustreamer"]


def test_parse_buildroot_package_version_resolves_major_var(tmp_path: Path) -> None:
    """Package version parser resolves simple $(PKG_VERSION_MAJOR) substitutions."""
    pkg = tmp_path / "package" / "htop"
    pkg.mkdir(parents=True)
    (pkg / "htop.mk").write_text("HTOP_VERSION = 2.0.2\n", encoding="utf-8")

    pkg2 = tmp_path / "package" / "libglib2"
    pkg2.mkdir(parents=True)
    (pkg2 / "libglib2.mk").write_text(
        "LIBGLIB2_VERSION_MAJOR = 2.54\nLIBGLIB2_VERSION = $(LIBGLIB2_VERSION_MAJOR).2\n",
        encoding="utf-8",
    )

    assert parse_buildroot_package_version(tmp_path, "htop") == (True, "2.0.2")
    assert parse_buildroot_package_version(tmp_path, "libglib2") == (True, "2.54.2")
    assert parse_buildroot_package_version(tmp_path, "ustreamer") == (False, "")


def test_audit_ustreamer_detects_rv1126_modifications(tmp_path: Path) -> None:
    """uStreamer auditor flags custom RV1126 encoders, Rockchip libs, and Buildroot absence."""
    rootfs = tmp_path / "rootfs"
    br = tmp_path / "br"
    (br / "package").mkdir(parents=True)
    (rootfs / "usr/bin").mkdir(parents=True)
    (rootfs / "usr/bin/ustreamer").write_bytes(
        ELF_MAGIC
        + b"<h3>&micro;Streamer v6.37</h3>\x00"
        + b"rv1126_h264_encoder\x00rv1126_mjpeg_encoder\x00libeasymedia.so.1\x00"
    )

    res = audit_ustreamer(rootfs, br)
    assert res["version"] == "6.37"
    assert res["present_in_buildroot"] is False
    assert res["encoder_markers"] == ["rv1126_h264_encoder", "rv1126_mjpeg_encoder"]
    assert res["rockchip_libs"] == ["libeasymedia.so.1"]
    assert res["artifacts"] == ["/usr/bin/ustreamer"]


def test_audit_copyleft_packages_and_full_pipeline(tmp_path: Path) -> None:
    """End-to-end audit classifies exact match, version mismatch, disabled, and missing."""
    rootfs = tmp_path / "rootfs"
    br = tmp_path / "br"
    (rootfs / "bin").mkdir(parents=True)
    (rootfs / "usr/bin").mkdir(parents=True)
    (br / "configs/rockchip").mkdir(parents=True)
    (br / "board/rockchip/common/base").mkdir(parents=True)

    # Defconfigs
    (br / "configs/rockchip/base.config").write_text(
        'BR2_PACKAGE_BUSYBOX_CONFIG="board/rockchip/common/base/busybox.config"\n'
        "BR2_PACKAGE_COREUTILS=y\nBR2_PACKAGE_LINUX_TOOLS_PERF=y\n",
        encoding="utf-8",
    )
    (br / "configs/rockchip_rv1126_rv1109_defconfig").write_text(
        '#include "base.config"\n', encoding="utf-8"
    )
    (br / "configs/rockchip_rv1126_rv1109_gl_rm1_defconfig").write_text(
        '#include "base.config"\n# BR2_PACKAGE_LINUX_TOOLS_PERF is not set\n',
        encoding="utf-8",
    )

    # Matching busybox configs
    bb_cfg = "CONFIG_ASH=y\n# CONFIG_HUSH is not set\n"
    (rootfs / "busybox.config").write_text(bb_cfg, encoding="utf-8")
    (br / "board/rockchip/common/base/busybox.config").write_text(bb_cfg, encoding="utf-8")

    # Packages in buildroot
    for pkg, ver in [("busybox", "1.27.2"), ("htop", "2.0.2"), ("linux-tools", "4.19")]:
        pdir = br / "package" / pkg
        pdir.mkdir(parents=True)
        (pdir / f"{pkg}.mk").write_text(f"{pkg.upper().replace('-', '_')}_VERSION = {ver}\n")

    # Shipped binaries
    (rootfs / "bin/busybox").write_bytes(ELF_MAGIC + b"BusyBox v1.27.2 (2025)\x00")
    (rootfs / "usr/bin/htop").write_bytes(ELF_MAGIC + b"htop 3.3.0 - dev team\x00")
    (rootfs / "usr/bin/perf").write_bytes(ELF_MAGIC + b"perf\x00")
    (rootfs / "usr/bin/ustreamer").write_bytes(
        ELF_MAGIC + b"&micro;Streamer v6.37\x00rv1126_h264_encoder\x00"
    )
    (rootfs / "usr/bin/ffmpeg").write_bytes(
        ELF_MAGIC
        + b"--enable-cross-compile --disable-gpl --enable-version3 "
        + b"--enable-rkmpp --enable-librga\x00"
    )

    mock_git = MagicMock(stdout="931056d024903a74c6adb669d88d56cf0165123b\n", returncode=0)
    with patch("analyze_buildroot_upstream.subprocess.run", return_value=mock_git):
        result = analyze_buildroot_upstream(rootfs, br)

    assert result.rm1_defconfig_added_enabled_count == 0
    assert result.rm1_defconfig_disabled_count == 1
    assert result.busybox_config_exact_match is True
    assert result.busybox_config_diff_count == 0
    assert result.ffmpeg_gpl_enabled is False
    assert result.ffmpeg_version3_enabled is True
    assert result.ustreamer_shipped_version == "6.37"
    assert result.ustreamer_present_in_upstream_buildroot is False

    by_pkg = {p["package"]: p for p in result.copyleft_packages}
    assert by_pkg["busybox"]["status"] == "enabled_version_match"
    assert by_pkg["htop"]["status"] == "version_mismatch"
    assert by_pkg["linux-tools-perf"]["status"] == "disabled_in_defconfig"
    assert by_pkg["ustreamer"]["status"] == "modified_missing_source"

    # Also test audit_copyleft_packages directly with all 5 fixture binaries
    assert len(audit_copyleft_packages(rootfs, br, {}, [], True)) == 5
