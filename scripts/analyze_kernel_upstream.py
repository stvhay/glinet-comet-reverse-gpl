#!/usr/bin/env python3
"""Compare shipped RM1 kernel binary and DTB against GL.iNet's published kernel-4.19 repo.

Usage:
    uv run python3 scripts/analyze_kernel_upstream.py [--write] [--format toml|json]

Performs two black-box, script-derived audits without requiring physical hardware:
1. Decompresses the shipped ARM zImage (LZ4-legacy) to extract the kernel banner,
   check for embedded IKCONFIG, and identify compiled-in drivers/compatible strings
   present in the shipped vmlinux that are absent from gl-inet/kernel-4.19.
2. Preprocesses and compiles gl-inet/kernel-4.19's rv1126-gl-rm1.dts with cpp+dtc,
   decompiles it to flat DTS, and runs a semantic node/property diff against the
   shipped firmware DTB (excluding auto-numbered phandles).
"""

import argparse
import re
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.logging import error, info, section, success, warn
from lib.output import output_json, output_toml

# LZ4 legacy frame magic used by Linux ARM zImage CONFIG_KERNEL_LZ4
LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"
LZ4_MAX_BLOCK_SIZE = 8 * 1024 * 1024
LZ4_TOKEN_MAX_NIBBLE = 15
LZ4_MIN_MATCH = 4
LZ4_BYTE_MAX = 255

# Properties that encode auto-assigned phandle IDs rather than semantic config diffs
_PHANDLE_PROPERTIES = frozenset(
    {
        "assigned-clock-parents",
        "assigned-clocks",
        "clocks",
        "connect",
        "cooling-device",
        "cpu-idle-states",
        "devfreq",
        "dmas",
        "extcon",
        "gpio-ranges",
        "interrupt-parent",
        "iommus",
        "logo-memory-region",
        "mboxes",
        "memory-region",
        "nvmem-cells",
        "operating-points-v2",
        "phys",
        "pinctrl-0",
        "pinctrl-1",
        "pinctrl-2",
        "pinctrl-3",
        "ports",
        "power-domains",
        "remote-endpoint",
        "resets",
        "rockchip,cif",
        "rockchip,grf",
        "rockchip,hw",
        "rockchip,pmu",
        "rockchip,pmugrf",
        "sound-dai",
        "thermal-sensors",
        "trip",
    }
)

# Common English words that produce false-positive "word,word" matches in binary strings
_PROSE_PREFIXES = frozenset(
    {
        "addr",
        "all",
        "also",
        "and",
        "but",
        "can",
        "case",
        "check",
        "close",
        "code",
        "data",
        "debug",
        "default",
        "disable",
        "else",
        "enable",
        "err",
        "error",
        "exit",
        "failed",
        "false",
        "flag",
        "for",
        "found",
        "free",
        "from",
        "get",
        "if",
        "info",
        "init",
        "into",
        "invalid",
        "list",
        "lock",
        "mask",
        "may",
        "missing",
        "mode",
        "name",
        "no",
        "none",
        "not",
        "note",
        "off",
        "on",
        "only",
        "open",
        "or",
        "port",
        "read",
        "reset",
        "see",
        "set",
        "size",
        "start",
        "stop",
        "the",
        "then",
        "true",
        "type",
        "unknown",
        "use",
        "wait",
        "warn",
        "when",
        "will",
        "with",
        "write",
        "yes",
    }
)

# Key RM1-specific compiled-in driver probes verified directly against vmlinux & upstream source
_TARGET_DRIVER_PROBES: list[tuple[str, str, list[str]]] = [
    (
        "lt6911c",
        "Lontium LT6911C/UXC HDMI-to-MIPI-CSI V4L2 bridge driver",
        ["lontium, lt6911", "lontium,lt6911c", "lt6911c_parse_of", "lt6911uxc.debug"],
    ),
    (
        "gl_hw_info",
        "GL.iNet hardware/factory-data platform driver (reads gl_hw DTS node)",
        ["gl-hw-info", "gl-hw-info_v1.0", "install gl_hw_info", "remove gl_hw_info"],
    ),
]


@dataclass(frozen=True, slots=True)
class MissingDriverEvidence:
    """Evidence that a compiled-in driver in shipped vmlinux is absent from upstream kernel."""

    driver: str
    description: str
    shipped_evidence: list[str]
    present_in_upstream_c_source: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "driver": self.driver,
            "description": self.description,
            "shipped_evidence": self.shipped_evidence,
            "present_in_upstream_c_source": self.present_in_upstream_c_source,
        }


@dataclass(frozen=True, slots=True)
class PropertyDiff:
    """A semantic property difference between shipped DTB and compiled upstream DTS."""

    node_path: str
    property_name: str
    shipped_value: str | None
    upstream_value: str | None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "node_path": self.node_path,
            "property_name": self.property_name,
        }
        if self.shipped_value is not None:
            result["shipped_value"] = self.shipped_value
        if self.upstream_value is not None:
            result["upstream_value"] = self.upstream_value
        return result


@dataclass(slots=True)
class KernelUpstreamAnalysis(AnalysisBase):
    """Results of comparing shipped RM1 kernel/DTB against GL.iNet kernel-4.19."""

    kernel_bin: str = ""
    vmlinux_size: int = 0
    lz4_offset: str = ""
    kernel_banner: str | None = None
    ikconfig_embedded: bool = False
    upstream_kernel_commit: str = ""
    upstream_dts_path: str = "arch/arm/boot/dts/rv1126-gl-rm1.dts"
    upstream_dts_compiles: bool = False
    shipped_dtb_node_count: int = 0
    upstream_dtb_node_count: int = 0
    semantic_property_diff_count: int = 0
    missing_driver_count: int = 0
    missing_drivers: list[MissingDriverEvidence] = field(default_factory=list)
    missing_compatibles: list[str] = field(default_factory=list)
    nodes_only_in_shipped: list[str] = field(default_factory=list)
    nodes_only_in_upstream: list[str] = field(default_factory=list)
    semantic_property_diffs: list[PropertyDiff] = field(default_factory=list)

    # Source metadata
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def _convert_complex_field(self, key: str, value: Any) -> tuple[bool, Any]:
        if key in ("missing_drivers", "semantic_property_diffs"):
            return True, [item.to_dict() for item in value]
        return False, None


def decompress_lz4_block(src: bytes) -> bytes:
    """Decompress a single raw LZ4 block in pure Python."""
    out = bytearray()
    i = 0
    n = len(src)

    while i < n:
        token = src[i]
        i += 1

        lit_len = token >> 4
        if lit_len == LZ4_TOKEN_MAX_NIBBLE:
            while i < n:
                extra = src[i]
                i += 1
                lit_len += extra
                if extra != LZ4_BYTE_MAX:
                    break

        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n:
            break

        if i + 2 > n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            break

        match_len = (token & 0x0F) + LZ4_MIN_MATCH
        if (token & 0x0F) == LZ4_TOKEN_MAX_NIBBLE:
            while i < n:
                extra = src[i]
                i += 1
                match_len += extra
                if extra != LZ4_BYTE_MAX:
                    break

        start = len(out) - offset
        for j in range(match_len):
            out.append(out[start + j])

    return bytes(out)


def decompress_lz4_zimage(zimage_bytes: bytes) -> tuple[bytes, int]:
    """Locate and decompress the LZ4-legacy piggy payload inside an ARM zImage.

    Returns:
        Tuple of (decompressed_vmlinux_bytes, lz4_magic_offset).

    Raises:
        ValueError: If LZ4-legacy magic is not found or decompression yields no data.
    """
    magic_offset = zimage_bytes.find(LZ4_LEGACY_MAGIC)
    if magic_offset == -1:
        raise ValueError("LZ4-legacy magic (0x02214c18) not found in kernel image")

    pos = magic_offset + len(LZ4_LEGACY_MAGIC)
    vmlinux = bytearray()

    while pos + 4 <= len(zimage_bytes):
        blk_size = struct.unpack_from("<I", zimage_bytes, pos)[0]
        if blk_size == 0 or blk_size > LZ4_MAX_BLOCK_SIZE or pos + 4 + blk_size > len(zimage_bytes):
            break
        pos += 4
        vmlinux.extend(decompress_lz4_block(zimage_bytes[pos : pos + blk_size]))
        pos += blk_size

    if not vmlinux:
        raise ValueError(f"Failed to decompress LZ4 payload at offset 0x{magic_offset:x}")

    return bytes(vmlinux), magic_offset


def extract_kernel_banner(vmlinux: bytes) -> str | None:
    """Extract the Linux version banner string from decompressed vmlinux."""
    match = re.search(rb"Linux version [0-9]+\.[0-9]+[^\x00\n]{0,220}", vmlinux)
    if match:
        return match.group(0).decode("ascii", errors="ignore").strip()
    return None


def probe_compiled_drivers(vmlinux: bytes, upstream_kernel: Path) -> list[MissingDriverEvidence]:
    """Verify whether probed compiled-in drivers exist in upstream kernel C sources."""
    results: list[MissingDriverEvidence] = []

    for driver_name, description, markers in _TARGET_DRIVER_PROBES:
        found_in_vmlinux = [m for m in markers if m.encode("ascii") in vmlinux]
        if not found_in_vmlinux:
            continue

        # Check if any marker appears in upstream .c or .h files (DTS-only mentions don't count)
        present_in_c = False
        for marker in found_in_vmlinux:
            r = subprocess.run(
                [
                    "git",
                    "-C",
                    str(upstream_kernel),
                    "grep",
                    "-q",
                    "-F",
                    marker,
                    "--",
                    "*.c",
                    "*.h",
                ],
                check=False,
                capture_output=True,
            )
            if r.returncode == 0:
                present_in_c = True
                break

        if not present_in_c:
            results.append(
                MissingDriverEvidence(
                    driver=driver_name,
                    description=description,
                    shipped_evidence=found_in_vmlinux,
                    present_in_upstream_c_source=False,
                )
            )

    return results


def find_missing_compatibles(vmlinux: bytes, upstream_kernel: Path) -> list[str]:
    """Find 'vendor,device' compatible strings in vmlinux absent from upstream .c/.h files."""
    compat_strings = sorted(
        {
            m.group(1).decode("ascii")
            for m in re.finditer(
                rb"\x00([a-z][a-z0-9_-]{1,20},\s*[a-z0-9][a-z0-9._-]{1,40})\x00", vmlinux
            )
        }
    )
    if not compat_strings:
        return []

    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as tf:
        tf.write("\n".join(compat_strings) + "\n")
        pattern_file = Path(tf.name)

    try:
        r = subprocess.run(
            [
                "git",
                "-C",
                str(upstream_kernel),
                "grep",
                "-h",
                "-o",
                "-F",
                "-f",
                str(pattern_file),
                "--",
                "*.c",
                "*.h",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        found = set(r.stdout.splitlines())
    finally:
        pattern_file.unlink(missing_ok=True)

    missing = []
    for compat in compat_strings:
        if compat in found:
            continue
        vendor = compat.split(",", 1)[0].strip()
        if vendor in _PROSE_PREFIXES:
            continue
        missing.append(compat)
    return missing


def parse_dts_nodes(dts_text: str) -> dict[str, dict[str, str]]:
    """Parse flattened DTS text into {node_path: {property_name: value}}."""
    nodes: dict[str, dict[str, str]] = {}
    stack: list[str] = []

    for raw_line in dts_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("/dts-v1/", "/memreserve/", "//")):
            continue

        if line.endswith("{"):
            name = line[:-1].strip()
            path = "/" if name == "/" else ("/" + "/".join([*stack[1:], name]) if stack else name)
            stack.append(name)
            nodes.setdefault(path, {})
        elif line == "};":
            if stack:
                stack.pop()
        elif "=" in line and stack:
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().rstrip(";")
            if key in ("phandle", "linux,phandle"):
                continue
            path = "/" if len(stack) == 1 else "/" + "/".join(stack[1:])
            nodes[path][key] = val

    return nodes


def _is_phandle_property(prop_name: str) -> bool:
    """Return True if a DTS property stores auto-assigned phandle numbers."""
    return (
        prop_name in _PHANDLE_PROPERTIES
        or prop_name.endswith("-supply")
        or prop_name.endswith("-gpios")
    )


def diff_dts_semantics(
    shipped_dts: str, upstream_dts: str
) -> tuple[int, int, list[str], list[str], list[PropertyDiff]]:
    """Compute node and non-phandle property diffs between two flattened DTS files."""
    s_nodes = {k: v for k, v in parse_dts_nodes(shipped_dts).items() if k != "/__symbols__"}
    u_nodes = {k: v for k, v in parse_dts_nodes(upstream_dts).items() if k != "/__symbols__"}

    only_shipped = sorted(set(s_nodes) - set(u_nodes))
    only_upstream = sorted(set(u_nodes) - set(s_nodes))

    diffs: list[PropertyDiff] = []
    for path in sorted(set(s_nodes) & set(u_nodes)):
        sp, up = s_nodes[path], u_nodes[path]
        for key in sorted(set(sp) | set(up)):
            if _is_phandle_property(key):
                continue
            sv, uv = sp.get(key), up.get(key)
            if sv != uv:
                diffs.append(
                    PropertyDiff(
                        node_path=path,
                        property_name=key,
                        shipped_value=sv,
                        upstream_value=uv,
                    )
                )

    return len(s_nodes), len(u_nodes), only_shipped, only_upstream, diffs


def compile_and_decompile_dts(upstream_kernel: Path, dts_rel_path: str) -> str | None:
    """Preprocess and compile an upstream DTS with cpp+dtc, then decompile to flat DTS."""
    dts_file = upstream_kernel / dts_rel_path
    if not dts_file.is_file():
        warn(f"Upstream DTS not found: {dts_file}")
        return None

    with tempfile.TemporaryDirectory(prefix="dts_compile_") as tmpdir:
        tmp = Path(tmpdir)
        preprocessed = tmp / "preprocessed.dts"
        compiled_dtb = tmp / "compiled.dtb"

        cpp_res = subprocess.run(
            [
                "cpp",
                "-nostdinc",
                "-I",
                str(upstream_kernel / "arch" / "arm" / "boot" / "dts"),
                "-I",
                str(upstream_kernel / "include"),
                "-undef",
                "-x",
                "assembler-with-cpp",
                str(dts_file),
                "-o",
                str(preprocessed),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if cpp_res.returncode != 0 or not preprocessed.exists():
            warn(f"cpp preprocessing failed: {cpp_res.stderr[:300]}")
            return None

        dtc_res = subprocess.run(
            ["dtc", "-@", "-I", "dts", "-O", "dtb", "-o", str(compiled_dtb), str(preprocessed)],
            capture_output=True,
            text=True,
            check=False,
        )
        if dtc_res.returncode != 0 or not compiled_dtb.exists():
            warn(f"dtc compilation failed: {dtc_res.stderr[:300]}")
            return None

        decomp_res = subprocess.run(
            ["dtc", "-I", "dtb", "-O", "dts", str(compiled_dtb)],
            capture_output=True,
            text=True,
            check=False,
        )
        if decomp_res.returncode != 0:
            warn(f"dtc decompilation failed: {decomp_res.stderr[:300]}")
            return None

        return decomp_res.stdout


def analyze_kernel_upstream(
    kernel_bin: Path,
    shipped_dts_path: Path,
    upstream_kernel: Path,
    dts_rel_path: str = "arch/arm/boot/dts/rv1126-gl-rm1.dts",
) -> KernelUpstreamAnalysis:
    """Run full kernel binary + DTS comparison against GL.iNet's published kernel-4.19."""
    analysis = KernelUpstreamAnalysis(
        kernel_bin=str(kernel_bin),
        upstream_dts_path=dts_rel_path,
    )
    analysis.add_metadata("kernel_bin", "filesystem", "shipped kernel zImage path")

    # Upstream commit hash
    rev = subprocess.run(
        ["git", "-C", str(upstream_kernel), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    analysis.upstream_kernel_commit = rev.stdout.strip() if rev.returncode == 0 else "unknown"
    analysis.add_metadata(
        "upstream_kernel_commit", "git", f"git -C {upstream_kernel.name} rev-parse HEAD"
    )

    # 1. Decompress shipped zImage and audit compiled-in drivers
    section("Decompressing shipped zImage")
    zimage_bytes = kernel_bin.read_bytes()
    vmlinux, lz4_off = decompress_lz4_zimage(zimage_bytes)
    analysis.vmlinux_size = len(vmlinux)
    analysis.lz4_offset = f"0x{lz4_off:x}"
    analysis.kernel_banner = extract_kernel_banner(vmlinux)
    analysis.ikconfig_embedded = b"IKCFG_ST" in vmlinux

    analysis.add_metadata("vmlinux_size", "lz4_decompression", "len(decompress_lz4_zimage(zImage))")
    analysis.add_metadata("lz4_offset", "binary_scan", "offset of LZ4-legacy magic 0x02214c18")
    if analysis.kernel_banner:
        analysis.add_metadata(
            "kernel_banner", "vmlinux_strings", "regex 'Linux version' in vmlinux"
        )
    analysis.add_metadata("ikconfig_embedded", "vmlinux_scan", "search for 'IKCFG_ST' in vmlinux")

    section("Auditing compiled-in drivers vs gl-inet/kernel-4.19")
    analysis.missing_drivers = probe_compiled_drivers(vmlinux, upstream_kernel)
    analysis.missing_driver_count = len(analysis.missing_drivers)
    analysis.add_metadata(
        "missing_driver_count",
        "vmlinux_vs_upstream",
        "count of compiled-in RM1 driver probes absent from gl-inet/kernel-4.19 *.c/*.h",
    )
    if analysis.missing_drivers:
        analysis.add_metadata(
            "missing_drivers",
            "vmlinux_vs_upstream",
            "vmlinux marker scan cross-checked with git grep -F -- '*.c' '*.h'",
        )

    analysis.missing_compatibles = find_missing_compatibles(vmlinux, upstream_kernel)
    if analysis.missing_compatibles:
        analysis.add_metadata(
            "missing_compatibles",
            "vmlinux_vs_upstream",
            "vendor,device strings in vmlinux absent from gl-inet/kernel-4.19 *.c/*.h",
        )

    # 2. Compile GL.iNet DTS and run semantic diff against shipped DTB
    section("Compiling GL.iNet DTS and diffing against shipped DTB")
    compiled_dts = compile_and_decompile_dts(upstream_kernel, dts_rel_path)
    if compiled_dts is not None and shipped_dts_path.is_file():
        analysis.upstream_dts_compiles = True
        shipped_dts = shipped_dts_path.read_text(encoding="utf-8", errors="ignore")
        s_cnt, u_cnt, only_s, only_u, diffs = diff_dts_semantics(shipped_dts, compiled_dts)
        analysis.shipped_dtb_node_count = s_cnt
        analysis.upstream_dtb_node_count = u_cnt
        analysis.nodes_only_in_shipped = only_s
        analysis.nodes_only_in_upstream = only_u
        analysis.semantic_property_diffs = diffs
        analysis.semantic_property_diff_count = len(diffs)

        analysis.add_metadata("upstream_dts_compiles", "cpp+dtc", f"cpp + dtc -@ on {dts_rel_path}")
        analysis.add_metadata(
            "shipped_dtb_node_count", "dts_parser", f"node count in {shipped_dts_path}"
        )
        analysis.add_metadata(
            "upstream_dtb_node_count", "dts_parser", f"node count in compiled {dts_rel_path}"
        )
        analysis.add_metadata(
            "semantic_property_diff_count",
            "dts_diff",
            "non-phandle property differences between shipped DTB and compiled upstream DTS",
        )
        if diffs:
            analysis.add_metadata(
                "semantic_property_diffs",
                "dts_diff",
                "semantic property comparison (excluding phandle IDs)",
            )
    else:
        analysis.add_metadata("upstream_dts_compiles", "cpp+dtc", f"cpp + dtc -@ on {dts_rel_path}")

    return analysis


SIMPLE_FIELDS = [
    "kernel_bin",
    "vmlinux_size",
    "lz4_offset",
    "kernel_banner",
    "ikconfig_embedded",
    "upstream_kernel_commit",
    "upstream_dts_path",
    "upstream_dts_compiles",
    "shipped_dtb_node_count",
    "upstream_dtb_node_count",
    "semantic_property_diff_count",
    "missing_driver_count",
]

COMPLEX_FIELDS = [
    "missing_drivers",
    "missing_compatibles",
    "nodes_only_in_shipped",
    "nodes_only_in_upstream",
    "semantic_property_diffs",
]


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Audit shipped RM1 kernel/DTB against GL.iNet kernel-4.19 repository"
    )
    parser.add_argument(
        "--kernel-bin",
        type=Path,
        default=Path("output/kernel/boot-kernel.bin"),
        help="Path to shipped kernel zImage (default: output/kernel/boot-kernel.bin)",
    )
    parser.add_argument(
        "--shipped-dts",
        type=Path,
        default=Path("output/dtb/kernel-fit.dts"),
        help="Path to decompiled shipped kernel DTS (default: output/dtb/kernel-fit.dts)",
    )
    parser.add_argument(
        "--upstream-kernel",
        type=Path,
        default=Path.home() / ".cache" / "glinet-comet-re" / "glinet-kernel-4.19",
        help="Path to cloned gl-inet/kernel-4.19 repository",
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
        help="Write TOML results to results/kernel_upstream.toml",
    )
    args = parser.parse_args()

    if not args.kernel_bin.is_file():
        error(f"Shipped kernel binary not found: {args.kernel_bin}")
        error("Run ./scripts/dump-kernels.sh first")
        sys.exit(1)

    if not args.upstream_kernel.is_dir():
        error(f"Upstream kernel repo not found: {args.upstream_kernel}")
        error("Clone https://github.com/gl-inet/kernel-4.19.git to that path first")
        sys.exit(1)

    info(f"Auditing {args.kernel_bin} against {args.upstream_kernel}")
    analysis = analyze_kernel_upstream(args.kernel_bin, args.shipped_dts, args.upstream_kernel)

    if args.format == "json":
        rendered = output_json(analysis)
    else:
        rendered = output_toml(
            analysis,
            title="Shipped RM1 kernel & DTB audit vs gl-inet/kernel-4.19",
            simple_fields=SIMPLE_FIELDS,
            complex_fields=COMPLEX_FIELDS,
        )

    if args.write:
        out_path = Path("results/kernel_upstream.toml")
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(rendered)
        success(f"Wrote {out_path}")
    else:
        print(rendered)

    success(
        f"Audit complete: {analysis.missing_driver_count} missing compiled-in drivers, "
        f"{analysis.semantic_property_diff_count} semantic DTB property diffs"
    )


if __name__ == "__main__":
    main()
