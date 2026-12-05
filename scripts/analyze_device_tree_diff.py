#!/usr/bin/env python3
"""Analyze device tree differences from reference.

Compares the decompiled device tree from firmware against the known
Rockchip RV1126 EVB reference to identify GL.iNet customizations.

This script is called by the template system (analysis.py:run_analysis)
to populate templates/wiki/Device-Tree-Analysis.md.j2.
"""

import difflib
from pathlib import Path
from typing import Any

# Reference information
REFERENCE_REPO = "https://gitlab.com/firefly-linux/kernel"
REFERENCE_TAG = "rv1126_rv1109/linux_release_v2.2.5g"
REFERENCE_FILE = "arch/arm/boot/dts/rv1126-evb-ddr3-v13.dts"

LOCAL_DTS = Path("output/dtb/kernel-fit.dts")
REFERENCE_DTS_CANDIDATES = (
    Path("output/test/rv1126-evb-ddr3-v13.dts"),
    Path("reference/rv1126-evb-ddr3-v13.dts"),
)


def _extract_model_and_compatible(content: str) -> tuple[str | None, str | None]:
    """Extract model and first compatible string from DTS content."""
    model = None
    compatible = None

    for line in content.splitlines():
        if "model = " in line and model is None:
            model = line.split('"')[1] if '"' in line else None
        if "compatible = " in line and compatible is None:
            parts = line.split('"')
            if len(parts) >= 2:  # noqa: PLR2004
                compatible = parts[1]

    return model, compatible


def _compute_customization_level(
    local_content: str, model: str | None, compatible: str | None
) -> tuple[str, str, str, str]:
    """Derive reference board and customization level from reference DTS or compatible string.

    Returns:
        (reference_board, ref_board_method, customization_level, customization_method)
    """
    ref_path = next((p for p in REFERENCE_DTS_CANDIDATES if p.exists()), None)
    if ref_path is not None:
        ref_content = ref_path.read_text(encoding="utf-8", errors="ignore")
        ref_model, ref_compat = _extract_model_and_compatible(ref_content)
        reference_board = ref_model or "Unknown"
        ref_method = f"parsed model from {ref_path}"

        # Unpreprocessed source DTS files use #include directives and cannot be
        # line-diffed meaningfully against a flattened decompiled DTB (~4500 lines).
        if "#include" in ref_content:
            compat_match = bool(compatible and ref_compat and compatible == ref_compat)
            model_match = bool(model and ref_model and model == ref_model)
            has_gl_hw = "gl_hw" in local_content or "gl-hw-info" in local_content
            if compat_match and (model_match or not has_gl_hw):
                level = "minimal"
            elif compat_match:
                level = "moderate"
            else:
                level = "extensive"
            level_method = (
                f"compared root model/compatible against unexpanded {ref_path} "
                f"(compatible_match={compat_match}, model_match={model_match}, gl_hw={has_gl_hw})"
            )
            return reference_board, ref_method, level, level_method

        local_lines = local_content.splitlines()
        ref_lines = ref_content.splitlines()
        diff_lines = list(difflib.unified_diff(ref_lines, local_lines, n=0))
        changed = sum(
            1
            for line in diff_lines
            if (line.startswith("+") and not line.startswith("+++"))
            or (line.startswith("-") and not line.startswith("---"))
        )
        total = max(len(local_lines), len(ref_lines), 1)
        ratio = changed / total
        if ratio < 0.15:  # noqa: PLR2004
            level = "minimal"
        elif ratio < 0.5:  # noqa: PLR2004
            level = "moderate"
        else:
            level = "extensive"
        level_method = f"difflib.unified_diff({ref_path}, {LOCAL_DTS}): {changed}/{total} lines"
        return reference_board, ref_method, level, level_method

    # No local reference DTS present: derive honestly from compatible string alone
    if compatible and "rv1126-evb-ddr3-v13" in compatible:
        reference_board = "Rockchip RV1126 EVB DDR3 V13"
        ref_method = f"matched compatible string '{compatible}' against known RV1126 EVB DTS"
        level = "minimal"
        level_method = (
            f"inferred from unmodified EVB compatible string '{compatible}' "
            "(local reference DTS not present for comparison)"
        )
    else:
        reference_board = "Unknown"
        ref_method = "no local reference DTS and compatible string did not match known EVB"
        level = "unknown"
        level_method = "local reference DTS not present for comparison"
    return reference_board, ref_method, level, level_method


def analyze() -> dict[str, Any]:
    """Analyze device tree and return results with source metadata.

    Returns:
        Dictionary with model, compatible, reference info, and GPL implications.
        Each value has corresponding _source and _method metadata fields.

    Raises:
        FileNotFoundError: If the local DTS file doesn't exist.
    """
    if not LOCAL_DTS.exists():
        raise FileNotFoundError(f"Decompiled DTS not found: {LOCAL_DTS}")

    content = LOCAL_DTS.read_text()
    model, compatible = _extract_model_and_compatible(content)
    ref_board, ref_board_method, cust_level, cust_method = _compute_customization_level(
        content, model, compatible
    )

    return {
        "model": model or "Unknown",
        "model_source": "device_tree_diff",
        "model_method": f"parsed 'model = ' property from {LOCAL_DTS}",
        "compatible": compatible or "Unknown",
        "compatible_source": "device_tree_diff",
        "compatible_method": f"parsed 'compatible = ' property from {LOCAL_DTS}",
        "reference_board": ref_board,
        "reference_board_source": "device_tree_diff",
        "reference_board_method": ref_board_method,
        "customization_level": cust_level,
        "customization_level_source": "device_tree_diff",
        "customization_level_method": cust_method,
        "gpl_implications": (
            "Device tree uses GPL-2.0+ licensed Rockchip sources. "
            f"Firmware model='{model or 'Unknown'}', compatible='{compatible or 'Unknown'}' "
            f"(customization level: {cust_level})."
        ),
        "gpl_implications_source": "device_tree_diff",
        "gpl_implications_method": "derived from extracted model, compatible, and DTS comparison",
        "reference_sources": [
            f"{REFERENCE_REPO}/-/blob/{REFERENCE_TAG}/{REFERENCE_FILE}",
            f"{REFERENCE_REPO}/-/blob/{REFERENCE_TAG}/arch/arm/boot/dts/rv1126.dtsi",
            f"{REFERENCE_REPO}/-/blob/{REFERENCE_TAG}/arch/arm/boot/dts/rv1126-evb-v13.dtsi",
        ],
        "reference_sources_source": "device_tree_diff",
        "reference_sources_method": (
            "GitLab repository URL construction from RV1126 reference kernel tag"
        ),
    }
