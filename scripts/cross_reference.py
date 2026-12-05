#!/usr/bin/env python3
"""Cross-reference Ghidra analysis against upstream kernel and U-Boot source.

Usage: ./scripts/cross_reference.py [--ghidra-dir DIR] [--upstream-dir DIR] [--format FORMAT]

Compares function names from Ghidra output against an indexed upstream source
tree to classify functions as: upstream_match or vendor_added.

Outputs: results/cross_reference.toml
"""

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lib.analysis_base import AnalysisBase
from lib.logging import error, info, section, success, warn
from lib.output import output_json, output_toml

# C keywords that can precede "(" and "{" but are never function definitions
_C_KEYWORDS = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "switch",
        "return",
        "sizeof",
        "typeof",
        "defined",
        "__attribute__",
        "case",
        "do",
        "struct",
        "union",
        "enum",
    }
)

# Match top-level C function definitions (not declarations ending in ';' or indented calls).
# Prefix stays on the same line (no '\n'); parameter list may span lines up to '){'.
_FUNC_DEF_RE = re.compile(
    r"^(?:[a-zA-Z_][\w\t *]*?[\s*])?([a-zA-Z_]\w*)\s*\([^;{}]*?\)\s*\{",
    re.MULTILINE,
)

# Match U-Boot command registrations: U_BOOT_CMD(name, ...) or U_BOOT_CMD_COMPLETE(name, ...)
_UBOOT_CMD_RE = re.compile(r"\bU_BOOT_CMD(?:_COMPLETE)?\s*\(\s*([a-zA-Z_]\w*)")


@dataclass(slots=True)
class UpstreamIndex:
    """In-memory index of function definitions and source filenames in an upstream tree."""

    functions: dict[str, str] = field(default_factory=dict)
    source_stems: set[str] = field(default_factory=set)


@dataclass(slots=True)
class ModifiedFunction:
    """A function that was found and classified."""

    name: str
    binary: str
    upstream_file: str | None
    classification: str  # "upstream_match" or "vendor_added"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "binary": self.binary,
            "upstream_file": self.upstream_file,
            "classification": self.classification,
        }


@dataclass(slots=True)
class VendorModule:
    """A kernel module not found in upstream — likely vendor-added."""

    name: str
    function_count: int
    gpl_symbols_used: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "function_count": self.function_count,
            "gpl_symbols_used": self.gpl_symbols_used,
        }


@dataclass(slots=True)
class CrossReferenceAnalysis(AnalysisBase):
    """Results of cross-referencing Ghidra output against upstream source."""

    upstream_kernel_version: str = ""
    upstream_uboot_version: str = ""
    total_functions_analyzed: int = 0
    unmodified_count: int = 0
    vendor_added_count: int = 0
    modified_functions: list[ModifiedFunction] = field(default_factory=list)
    vendor_modules: list[VendorModule] = field(default_factory=list)

    # Source metadata
    _source: dict[str, str] = field(default_factory=dict)
    _method: dict[str, str] = field(default_factory=dict)
    _reproducibility: dict[str, str] = field(default_factory=dict)
    _hardware_metadata: dict[str, dict[str, str]] = field(default_factory=dict)

    def _convert_complex_field(self, key: str, value: Any) -> tuple[bool, Any]:
        if key in ("modified_functions", "vendor_modules"):
            return True, [item.to_dict() for item in value]
        return False, None


def build_upstream_index(upstream_dir: Path) -> UpstreamIndex:
    """Build a single-pass index of C function definitions and file stems.

    Scans *.c and *.h files once so per-function lookups are O(1) instead of
    spawning a recursive grep subprocess per function.

    Args:
        upstream_dir: Root of upstream source tree

    Returns:
        UpstreamIndex mapping function names to relative file paths
    """
    index = UpstreamIndex()
    if not upstream_dir.exists():
        return index

    source_files = sorted(
        list(upstream_dir.rglob("*.c")) + list(upstream_dir.rglob("*.h")),
    )

    for src_file in source_files:
        if not src_file.is_file():
            continue

        rel_path = str(src_file.relative_to(upstream_dir))
        index.source_stems.add(src_file.stem.replace("-", "_"))

        try:
            content = src_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for match in _FUNC_DEF_RE.finditer(content):
            func_name = match.group(1)
            if func_name not in _C_KEYWORDS and func_name not in index.functions:
                index.functions[func_name] = rel_path

        for match in _UBOOT_CMD_RE.finditer(content):
            cmd_name = match.group(1)
            for candidate in (cmd_name, f"do_{cmd_name}"):
                if candidate not in index.functions:
                    index.functions[candidate] = rel_path

    return index


def find_function_in_upstream(
    func_name: str,
    upstream_dir: Path,
    upstream_index: UpstreamIndex | None = None,
) -> str | None:
    """Look up a function definition in an upstream source tree.

    Uses a pre-built UpstreamIndex when provided (O(1)), or builds an index
    from upstream_dir on demand.

    Args:
        func_name: Function name to search for
        upstream_dir: Root of upstream source tree
        upstream_index: Optional pre-built UpstreamIndex for fast repeated lookups

    Returns:
        Relative path to file defining the function, or None
    """
    if not upstream_dir.exists():
        return None

    idx = upstream_index if upstream_index is not None else build_upstream_index(upstream_dir)
    return idx.functions.get(func_name)


def classify_function(_func_name: str, upstream_file: str | None) -> str:
    """Classify a function based on upstream presence.

    Args:
        _func_name: Function name (reserved for future heuristics)
        upstream_file: File path in upstream if found, None otherwise

    Returns:
        Classification string: "upstream_match" or "vendor_added"
    """
    if upstream_file is not None:
        return "upstream_match"
    return "vendor_added"


def _detect_upstream_version(upstream_dir: Path | None) -> str:
    """Detect upstream version from git tag or top-level Makefile."""
    if upstream_dir is None or not upstream_dir.exists():
        return "unavailable"

    try:
        result = subprocess.run(
            ["git", "-C", str(upstream_dir), "describe", "--tags", "--exact-match"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().lstrip("v")
    except (OSError, subprocess.SubprocessError):
        pass

    makefile = upstream_dir / "Makefile"
    if makefile.is_file():
        try:
            text = makefile.read_text(encoding="utf-8", errors="ignore")[:2048]
            ver = re.search(r"^VERSION\s*=\s*(\S+)", text, re.MULTILINE)
            patch = re.search(r"^PATCHLEVEL\s*=\s*(\S+)", text, re.MULTILINE)
            sub = re.search(r"^SUBLEVEL\s*=\s*(\S+)", text, re.MULTILINE)
            if ver and patch:
                parts = [ver.group(1), patch.group(1)]
                if sub and sub.group(1) != "0":
                    parts.append(sub.group(1))
                return ".".join(parts)
        except OSError:
            pass

    return "unknown"


def _get_module_functions(
    ghidra_dir: Path, ko_json: Path, module_name: str
) -> list[dict[str, Any]]:
    """Get function list for a module from generic or ko analysis."""
    generic_json = ghidra_dir / f"generic_{module_name}.json"
    if generic_json.exists():
        try:
            data = json.loads(generic_json.read_text())
            raw_functions = data.get("functions", [])
            if isinstance(raw_functions, list) and raw_functions:
                return [f for f in raw_functions if isinstance(f, dict)]
        except (json.JSONDecodeError, OSError):
            pass

    # Fall back to ko analysis for at least init/exit
    try:
        ko_data = json.loads(ko_json.read_text())
    except (json.JSONDecodeError, OSError):
        return []

    fallback_functions: list[dict[str, Any]] = []
    module_init = ko_data.get("module_init")
    if isinstance(module_init, dict):
        fallback_functions.append(module_init)
    module_exit = ko_data.get("module_exit")
    if isinstance(module_exit, dict):
        fallback_functions.append(module_exit)
    return fallback_functions


def _classify_functions(
    functions: list[dict[str, Any]],
    binary_name: str,
    upstream: Path,
    upstream_index: UpstreamIndex,
    analysis: CrossReferenceAnalysis,
) -> tuple[int, int, int]:
    """Classify functions against upstream index, returns (analyzed, matches, vendor)."""
    analyzed = 0
    matches = 0
    vendor = 0
    for func in functions:
        name = func.get("name", "")
        if not name or func.get("is_thunk", False):
            continue

        analyzed += 1
        upstream_file = find_function_in_upstream(name, upstream, upstream_index)
        classification = classify_function(name, upstream_file)

        if classification == "upstream_match":
            matches += 1
        else:
            vendor += 1

        analysis.modified_functions.append(
            ModifiedFunction(
                name=name,
                binary=binary_name,
                upstream_file=upstream_file,
                classification=classification,
            )
        )
    return analyzed, matches, vendor


def _process_kernel_modules(
    ghidra_dir: Path,
    kernel_upstream: Path | None,
    analysis: CrossReferenceAnalysis,
) -> tuple[int, int, int]:
    """Process all kernel module JSON files. Returns (analyzed, matches, vendor)."""
    if not kernel_upstream or not kernel_upstream.exists():
        return 0, 0, 0

    kernel_index = build_upstream_index(kernel_upstream)
    total_analyzed = 0
    total_matches = 0
    total_vendor = 0

    for ko_json in sorted(ghidra_dir.glob("ko_*.json")):
        module_name = ko_json.stem.removeprefix("ko_")
        functions = _get_module_functions(ghidra_dir, ko_json, module_name)
        if not functions:
            continue

        a, m, v = _classify_functions(
            functions, f"{module_name}.ko", kernel_upstream, kernel_index, analysis
        )
        total_analyzed += a
        total_matches += m
        total_vendor += v

        # Check if the module itself exists upstream (by source filename, symbol, or matched funcs)
        normalized_mod = module_name.replace("-", "_")
        module_in_upstream = (
            normalized_mod in kernel_index.source_stems
            or normalized_mod in kernel_index.functions
            or m > 0
        )

        if not module_in_upstream:
            try:
                ko_data = json.loads(ko_json.read_text())
                gpl_syms = [
                    s.get("name", "")
                    for s in ko_data.get("exported_symbols", [])
                    if s.get("is_gpl")
                ]
            except (json.JSONDecodeError, OSError):
                gpl_syms = []

            analysis.vendor_modules.append(
                VendorModule(
                    name=f"{module_name}.ko",
                    function_count=len(functions),
                    gpl_symbols_used=gpl_syms,
                )
            )

    return total_analyzed, total_matches, total_vendor


def _process_uboot(
    ghidra_dir: Path,
    uboot_upstream: Path | None,
    analysis: CrossReferenceAnalysis,
) -> tuple[int, int, int]:
    """Process U-Boot JSON results. Returns (analyzed, matches, vendor)."""
    uboot_json = ghidra_dir / "uboot.json"
    if not uboot_json.exists() or not uboot_upstream or not uboot_upstream.exists():
        return 0, 0, 0

    try:
        data = json.loads(uboot_json.read_text())
    except (json.JSONDecodeError, OSError) as e:
        warn(f"Failed to read uboot.json: {e}")
        return 0, 0, 0

    uboot_index = build_upstream_index(uboot_upstream)
    commands = [{"name": c.get("name", "")} for c in data.get("commands", []) if c.get("name")]
    return _classify_functions(commands, "u-boot", uboot_upstream, uboot_index, analysis)


def parse_and_classify(
    ghidra_dir: Path,
    kernel_upstream: Path | None,
    uboot_upstream: Path | None,
    analysis: CrossReferenceAnalysis,
) -> None:
    """Parse Ghidra results and classify functions against upstream.

    Args:
        ghidra_dir: Path to results/ghidra/ with JSON files
        kernel_upstream: Path to upstream kernel source (or None to skip)
        uboot_upstream: Path to upstream U-Boot source (or None to skip)
        analysis: CrossReferenceAnalysis to populate
    """
    if not ghidra_dir.exists():
        warn(f"Ghidra results not found: {ghidra_dir}")
        return

    ka, km, kv = _process_kernel_modules(ghidra_dir, kernel_upstream, analysis)
    ua, um, uv = _process_uboot(ghidra_dir, uboot_upstream, analysis)

    analysis.total_functions_analyzed = ka + ua
    analysis.unmodified_count = km + um
    analysis.vendor_added_count = kv + uv
    analysis.add_metadata(
        "total_functions_analyzed",
        "cross_reference",
        "count of functions analyzed from Ghidra JSON output",
    )
    analysis.add_metadata(
        "unmodified_count",
        "cross_reference",
        "count of functions matching upstream C definitions",
    )
    analysis.add_metadata(
        "vendor_added_count",
        "cross_reference",
        "count of functions absent from upstream C definitions",
    )
    if analysis.modified_functions:
        analysis.add_metadata(
            "modified_functions",
            "cross_reference",
            "per-function lookup against indexed upstream C definitions",
        )
    if analysis.vendor_modules:
        analysis.add_metadata(
            "vendor_modules",
            "cross_reference",
            "kernel modules with no matching upstream source or functions",
        )


SIMPLE_FIELDS = [
    "upstream_kernel_version",
    "upstream_uboot_version",
    "total_functions_analyzed",
    "unmodified_count",
    "vendor_added_count",
]

COMPLEX_FIELDS = [
    "modified_functions",
    "vendor_modules",
]


def main() -> None:
    """CLI entry point for cross-reference analysis."""
    parser = argparse.ArgumentParser(
        description="Cross-reference Ghidra output against upstream source",
    )
    parser.add_argument(
        "--ghidra-dir",
        default="results/ghidra",
        help="Path to Ghidra JSON results (default: results/ghidra)",
    )
    parser.add_argument(
        "--upstream-dir",
        default=str(Path.home() / ".cache" / "glinet-comet-re" / "upstream"),
        help="Path to upstream source cache (default: ~/.cache/glinet-comet-re/upstream)",
    )
    parser.add_argument(
        "--format",
        choices=["toml", "json"],
        default="toml",
        help="Output format (default: toml)",
    )
    args = parser.parse_args()

    ghidra_dir = Path(args.ghidra_dir)
    upstream_dir = Path(args.upstream_dir)

    kernel_path = upstream_dir / "linux"
    uboot_path = upstream_dir / "u-boot"

    if not ghidra_dir.exists():
        error(f"Ghidra results not found: {ghidra_dir}")
        error("Run analyze_ghidra.py first")
        sys.exit(1)

    section("Cross-referencing Ghidra output against upstream source")

    kernel_upstream: Path | None = None
    if kernel_path.exists():
        info(f"Kernel upstream: {kernel_path}")
        kernel_upstream = kernel_path
    else:
        warn(f"Kernel upstream not found: {kernel_path}")
        warn("Run scripts/fetch_upstream.sh first")

    uboot_upstream: Path | None = None
    if uboot_path.exists():
        info(f"U-Boot upstream: {uboot_path}")
        uboot_upstream = uboot_path
    else:
        warn(f"U-Boot upstream not found: {uboot_path}")

    analysis = CrossReferenceAnalysis(
        upstream_kernel_version=_detect_upstream_version(kernel_upstream),
        upstream_uboot_version=_detect_upstream_version(uboot_upstream),
    )
    analysis.add_metadata(
        "upstream_kernel_version",
        "upstream_source",
        "git describe --tags / Makefile in upstream kernel tree",
    )
    analysis.add_metadata(
        "upstream_uboot_version",
        "upstream_source",
        "git describe --tags / Makefile in upstream U-Boot tree",
    )

    parse_and_classify(ghidra_dir, kernel_upstream, uboot_upstream, analysis)

    if args.format == "json":
        print(output_json(analysis))
    else:
        print(
            output_toml(
                analysis,
                title="Cross-reference analysis: firmware vs upstream",
                simple_fields=SIMPLE_FIELDS,
                complex_fields=COMPLEX_FIELDS,
            )
        )

    success(
        f"Cross-reference complete: {analysis.total_functions_analyzed} functions analyzed, "
        f"{analysis.vendor_added_count} vendor-added"
    )


def analyze() -> dict[str, Any]:
    """Template framework entry point: cross-reference existing Ghidra intermediates."""
    project_root = Path(__file__).parent.parent
    ghidra_dir = project_root / "results" / "ghidra"
    upstream_dir = Path.home() / ".cache" / "glinet-comet-re" / "upstream"
    kernel_path = upstream_dir / "linux"
    uboot_path = upstream_dir / "u-boot"
    kernel_upstream = kernel_path if kernel_path.exists() else None
    uboot_upstream = uboot_path if uboot_path.exists() else None

    result = CrossReferenceAnalysis(
        upstream_kernel_version=_detect_upstream_version(kernel_upstream),
        upstream_uboot_version=_detect_upstream_version(uboot_upstream),
    )
    parse_and_classify(ghidra_dir, kernel_upstream, uboot_upstream, result)
    return result.to_dict()


if __name__ == "__main__":
    main()
