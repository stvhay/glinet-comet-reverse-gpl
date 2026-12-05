#!/usr/bin/env bash
# Orchestrator for Ghidra headless analysis of firmware binaries.
# Usage: ./scripts/ghidra/run_ghidra_analysis.sh [--processor SPEC] <extracted_firmware_dir>
#
# Expects extracted firmware with rootfs containing .ko files and U-Boot binary.
# Runs all analysis scripts in a single analyzeHeadless pass per binary to avoid
# redundant JVM startup and auto-analysis overhead.
# Outputs JSON files to results/ghidra/

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
RESULTS_DIR="${PROJECT_ROOT}/results/ghidra"
GHIDRA_PROJECT_DIR=""
PROCESSOR_OVERRIDE="${GHIDRA_PROCESSOR:-}"
RAW_BINARY_DEFAULT_PROCESSOR="ARM:LE:32:v7"

usage() {
    echo "Usage: $0 [--processor SPEC] <extracted_firmware_dir>"
    echo ""
    echo "Options:"
    echo "  --processor SPEC        Override Ghidra processor spec (e.g. ARM:LE:32:v7)."
    echo "                          ELF binaries auto-detect by default; raw binaries fall back to ${RAW_BINARY_DEFAULT_PROCESSOR}."
    echo ""
    echo "Arguments:"
    echo "  extracted_firmware_dir  Path to extracted firmware (contains rootfs, u-boot, etc.)"
    exit 1
}

cleanup() {
    if [[ -n "${GHIDRA_PROJECT_DIR}" && -d "${GHIDRA_PROJECT_DIR}" ]]; then
        echo "[INFO] Cleaning up Ghidra project directory: ${GHIDRA_PROJECT_DIR}"
        rm -rf "${GHIDRA_PROJECT_DIR}"
    fi
}
trap cleanup EXIT

is_elf_binary() {
    local binary_path="$1"
    local magic
    magic="$(xxd -l 4 -p "${binary_path}" 2>/dev/null || echo "")"
    [[ "${magic}" == "7f454c46" ]]
}

# Run a single analyzeHeadless pass with multiple -postScript invocations.
# Args: <binary_path> <project_suffix> <script1:out1> [<script2:out2> ...]
analyze_binary_multi() {
    local binary_path="$1"
    local project_suffix="$2"
    shift 2

    local binary_name
    binary_name="$(basename "${binary_path}")"
    echo "[INFO] Analyzing ${binary_name} (single headless pass)..."

    local cmd=(
        analyzeHeadless
        "${GHIDRA_PROJECT_DIR}"
        "analysis_${project_suffix}"
        -import "${binary_path}"
        -deleteProject
        -scriptlog "${RESULTS_DIR}/${project_suffix}_script.log"
    )

    if [[ -n "${PROCESSOR_OVERRIDE}" ]]; then
        cmd+=(-processor "${PROCESSOR_OVERRIDE}")
    elif ! is_elf_binary "${binary_path}"; then
        cmd+=(-processor "${RAW_BINARY_DEFAULT_PROCESSOR}")
    fi

    local spec script_name out_name out_path
    local expected_outputs=()
    for spec in "$@"; do
        script_name="${spec%%:*}"
        out_name="${spec#*:}"
        out_path="${RESULTS_DIR}/${out_name}.json"
        cmd+=(-postScript "${SCRIPT_DIR}/${script_name}" "${out_path}")
        expected_outputs+=("${out_path}")
    done

    if ! "${cmd[@]}" >/dev/null 2>&1; then
        echo "[WARN] Ghidra analysis failed for ${binary_name}, continuing..."
        return 1
    fi

    local produced=0
    for out_path in "${expected_outputs[@]}"; do
        if [[ -s "${out_path}" ]]; then
            echo "[OK] Wrote ${out_path}"
            produced=$((produced + 1))
        else
            echo "[WARN] Expected output missing or empty: ${out_path}"
        fi
    done

    [[ ${produced} -gt 0 ]]
}

find_uboot_binary() {
    local firmware_dir="$1"
    local candidate
    while IFS= read -r -d '' candidate; do
        case "${candidate}" in
            *.json|*.log|*.dts|*.dtb|*.md|*.txt|*.gz)
                continue
                ;;
        esac
        echo "${candidate}"
        return 0
    done < <(
        find "${firmware_dir}" -type f \
            \( -iname "u-boot-nodtb.bin" -o -iname "u-boot.bin" -o -iname "uboot.bin" -o -iname "u-boot" \) \
            -print0 2>/dev/null
    )
    return 1
}

main() {
    local firmware_dir=""

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --processor)
                if [[ $# -lt 2 ]]; then
                    echo "[ERROR] --processor requires a value"
                    usage
                fi
                PROCESSOR_OVERRIDE="$2"
                shift 2
                ;;
            -h|--help)
                usage
                ;;
            -*)
                echo "[ERROR] Unknown option: $1"
                usage
                ;;
            *)
                firmware_dir="$1"
                shift
                ;;
        esac
    done

    if [[ -z "${firmware_dir}" ]]; then
        usage
    fi

    if [[ ! -d "${firmware_dir}" ]]; then
        echo "[ERROR] Directory not found: ${firmware_dir}"
        exit 1
    fi

    # Verify analyzeHeadless is available
    if ! command -v analyzeHeadless &>/dev/null; then
        echo "[ERROR] analyzeHeadless not found. Run within 'nix develop' shell."
        exit 1
    fi

    # Set up output and temp directories
    mkdir -p "${RESULTS_DIR}"
    GHIDRA_PROJECT_DIR="$(mktemp -d /tmp/ghidra_project_XXXXXX)"
    echo "[INFO] Ghidra project dir: ${GHIDRA_PROJECT_DIR}"
    echo "[INFO] Results dir: ${RESULTS_DIR}"

    local analyzed=0
    local failed=0

    # Find and analyze kernel modules (single pass per .ko running all 3 scripts)
    echo "[INFO] Searching for kernel modules in ${firmware_dir}..."
    while IFS= read -r -d '' ko_file; do
        local ko_name
        ko_name="$(basename "${ko_file}" .ko)"
        if analyze_binary_multi "${ko_file}" "ko_${ko_name}" \
            "analyze_kernel_module.py:ko_${ko_name}" \
            "analyze_binary.py:generic_${ko_name}" \
            "reconstruct_structs.py:structs_${ko_name}"; then
            analyzed=$((analyzed + 1))
        else
            failed=$((failed + 1))
        fi
    done < <(find "${firmware_dir}" -name "*.ko" -type f -print0 2>/dev/null)

    # Find and analyze U-Boot binary recursively
    local uboot_bin=""
    uboot_bin="$(find_uboot_binary "${firmware_dir}" || true)"

    if [[ -n "${uboot_bin}" ]]; then
        echo "[INFO] Found U-Boot binary: ${uboot_bin}"
        if analyze_binary_multi "${uboot_bin}" "uboot" \
            "analyze_uboot_binary.py:uboot" \
            "analyze_binary.py:generic_uboot" \
            "reconstruct_structs.py:structs_uboot"; then
            analyzed=$((analyzed + 1))
        else
            failed=$((failed + 1))
        fi
    else
        echo "[WARN] No U-Boot binary found in ${firmware_dir}"
    fi

    # Summary
    echo ""
    echo "[INFO] Ghidra analysis complete."
    echo "[INFO] Analyzed: ${analyzed} binaries"
    echo "[INFO] Failed: ${failed} binaries"
    echo "[INFO] Results: ${RESULTS_DIR}/"
    ls -la "${RESULTS_DIR}/"*.json 2>/dev/null || echo "[WARN] No JSON output files."
}

main "$@"
