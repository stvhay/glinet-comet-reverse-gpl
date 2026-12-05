#!/usr/bin/env bash
# GL.iNet Comet Firmware Analysis - Main Script
#
# Usage: ./scripts/analyze.sh [OPTIONS] [FIRMWARE_URL_OR_PATH]
#
# This script orchestrates all analysis modules to generate a comprehensive
# GPL compliance report for the GL.iNet Comet (GL-RM1) firmware.
#
# Modules (can also be run individually):
#   analyze_binwalk.py            - Firmware structure analysis
#   analyze_device_trees.py       - Device tree extraction
#   analyze_uboot.py              - U-Boot bootloader analysis
#   analyze_boot_process.py       - Boot chain documentation
#   analyze_rootfs.py             - Rootfs, licenses, packages
#   analyze_network_services.py   - Network attack surface
#   analyze_proprietary_blobs.py  - Vendor binary inventory
#   analyze_secure_boot.py        - Secure boot configuration

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091  # lib/common.sh is sourced at runtime
source "$SCRIPT_DIR/lib/common.sh"

# ==============================================================================
# Command-line parsing
# ==============================================================================
usage() {
    cat << EOF
Usage: $0 [OPTIONS] [FIRMWARE_URL_OR_PATH]

Analyze GL.iNet Comet (GL-RM1) firmware for GPL compliance.

Options:
  -h, --help     Show this help message
  -l, --list     List known firmware versions
  -o DIR         Output directory (default: output/)
  -m MODULE      Run only specific module(s), comma-separated
                 Available: binwalk,device-trees,uboot,boot-process,
                           rootfs,network-services,proprietary-blobs,secure-boot,all
  -f, --force    Force re-analysis (ignore cached results)
  -v, --verbose  Verbose output

Arguments:
  FIRMWARE_URL_OR_PATH   URL or local path to firmware .img file

Examples:
  $0                              # Analyze default firmware (1.7.2)
  $0 -m binwalk,rootfs            # Only run binwalk and rootfs analysis
  $0 https://example.com/fw.img   # Analyze specific firmware
  $0 ./local-firmware.img         # Analyze local file

Environment Variables:
  FIRMWARE_URL   Override firmware URL
  OUTPUT_DIR     Override output directory
  WORK_DIR       Override working directory

EOF
}

list_versions() {
    echo "Known Firmware Versions:"
    echo "  1.7.2 - https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2-1128-1764344791.img"
    echo ""
    echo "Check https://dl.gl-inet.com/kvm/rm1/ for other versions."
}

# Parse arguments
MODULES="all"
VERBOSE=""
export VERBOSE
FORCE=""

while [[ $# -gt 0 ]]; do
    case $1 in
        -h|--help)
            usage
            exit 0
            ;;
        -l|--list)
            list_versions
            exit 0
            ;;
        -o)
            if [[ $# -lt 2 ]]; then
                error "-o requires a directory argument"
                usage
                exit 1
            fi
            OUTPUT_DIR="$2"
            shift 2
            ;;
        -m)
            if [[ $# -lt 2 ]]; then
                error "-m requires a module list argument"
                usage
                exit 1
            fi
            MODULES="$2"
            shift 2
            ;;
        -f|--force)
            FORCE="1"
            shift
            ;;
        -v|--verbose)
            VERBOSE="1"
            shift
            ;;
        -*)
            error "Unknown option: $1"
            usage
            exit 1
            ;;
        *)
            FIRMWARE_ARG="$1"
            shift
            ;;
    esac
done

# ==============================================================================
# Main
# ==============================================================================

# Initialize
init_dirs

# Create results directory for TOML cache files
RESULTS_DIR="${RESULTS_DIR:-$PROJECT_ROOT/results}"
mkdir -p "$RESULTS_DIR"

# Banner
echo "=============================================="
echo "  GL.iNet Comet (RM1) Firmware Analysis"
echo "=============================================="
echo ""

# Get firmware
FIRMWARE=$(get_firmware "${FIRMWARE_ARG:-}")
FIRMWARE_FILE=$(basename "$FIRMWARE")
FIRMWARE_VERSION=$(extract_version "$FIRMWARE")

info "Firmware: $FIRMWARE_FILE"
info "Version: $FIRMWARE_VERSION"
info "Output: $OUTPUT_DIR"
info "Results cache: $RESULTS_DIR"
[[ -n "$FORCE" ]] && info "Force mode: ignoring cached results"
echo ""

# Run extraction (shared by all modules)
section "Extracting Firmware"
EXTRACT_DIR=$(extract_firmware "$FIRMWARE")
export EXTRACT_DIR
export FIRMWARE
export OUTPUT_DIR
export WORK_DIR

# ==============================================================================
# Module execution functions
# ==============================================================================

# Track errors
FAILED_MODULES=()

should_run() {
    local name="$1"
    [[ "$MODULES" == "all" ]] || [[ ",$MODULES," == *",$name,"* ]]
}

# Run a Python analysis script that outputs TOML/JSON
run_python_module() {
    local name="$1"
    local normalized="${name//-/_}"
    local script="$SCRIPT_DIR/analyze_${normalized}.py"
    local result_file="$RESULTS_DIR/${normalized}.toml"

    if [[ ! -f "$script" ]]; then
        warn "Module not found: $script"
        FAILED_MODULES+=("$name")
        return 1
    fi

    # Check if cached result exists and is newer than script
    if [[ -z "$FORCE" ]] && [[ -f "$result_file" ]] && [[ "$result_file" -nt "$script" ]]; then
        info "Using cached result: ${normalized}.toml"
        return 0
    fi

    section "Running: $name (Python)"
    # Keep stdout (TOML) separate from stderr (logs) so results/*.toml stays valid TOML
    local tmp_result="${result_file}.tmp"
    if uv run python3 "$script" "$FIRMWARE" --format toml > "$tmp_result"; then
        mv "$tmp_result" "$result_file"
        success "Cached result: ${normalized}.toml"
        return 0
    else
        rm -f "$tmp_result"
        error "Failed: $name"
        FAILED_MODULES+=("$name")
        return 1
    fi
}

# ==============================================================================
# Run analysis modules
# ==============================================================================

for mod in binwalk device-trees uboot rootfs boot-process network-services proprietary-blobs secure-boot; do
    if should_run "$mod"; then
        run_python_module "$mod" || true
    fi
done

# ==============================================================================
# Render wiki templates
# ==============================================================================

if [[ -x "$SCRIPT_DIR/render_wiki.sh" ]]; then
    section "Rendering Wiki Templates"
    if "$SCRIPT_DIR/render_wiki.sh"; then
        success "Wiki pages generated"
    else
        warn "Wiki rendering failed (this is non-fatal)"
    fi
fi

# ==============================================================================
# Generate Summary
# ==============================================================================
section "Generating Summary"

ROOTFS=$(find_rootfs "$EXTRACT_DIR" 2>/dev/null || true)

{
    cat << EOF
# GPL Compliance Analysis Summary

**GL.iNet Comet (RM1) Firmware**

Generated: $(date -u +%Y-%m-%dT%H:%M:%SZ)

## Firmware Source

| Property | Value |
|----------|-------|
| Version | $FIRMWARE_VERSION |
| Filename | \`$FIRMWARE_FILE\` |

## Analysis Modules

Each module can be run individually for specific analysis:

| Module | Output |
|--------|--------|
EOF

    # Generate module table from Python analysis scripts
    for script in "$SCRIPT_DIR"/analyze_*.py; do
        [[ -f "$script" ]] || continue
        name=$(basename "$script")
        # Extract module description from docstring first line
        desc=$(python3 -c "
import ast, sys
with open(sys.argv[1]) as f:
    tree = ast.parse(f.read())
doc = ast.get_docstring(tree)
print(doc.split(chr(10))[0] if doc else '-')
" "$script" 2>/dev/null || echo "-")
        echo "| \`$name\` | $desc |"
    done

    cat << 'EOF'

## Output Files

| File | Description |
|------|-------------|
EOF

    # List all generated files
    for f in "$OUTPUT_DIR"/*.md; do
        [[ -f "$f" ]] || continue
        name=$(basename "$f")
        # Get first line after header for description
        desc=$(sed -n '3p' "$f" 2>/dev/null | head -c 50 || echo "Analysis output")
        echo "| [$name]($name) | $desc |"
    done

    cat << EOF

## GPL Components Identified

EOF

    if [[ -n "$ROOTFS" && -f "$ROOTFS/etc/os-release" ]]; then
        echo "### Build System"
        echo ""
        grep -E "^(NAME|VERSION|PRETTY_NAME)=" "$ROOTFS/etc/os-release" 2>/dev/null | \
            while read -r line; do echo "- $line"; done || true
        echo ""
    fi

    if [[ -f "$ROOTFS/bin/busybox" ]]; then
        version=$(strings "$ROOTFS/bin/busybox" 2>/dev/null | grep -i "busybox v" | head -1 || echo "unknown")
        echo "### BusyBox"
        echo ""
        echo "- **Version:** \`$version\`"
        echo ""
    fi

} > "$OUTPUT_DIR/SUMMARY.md"

success "Wrote SUMMARY.md"

# ==============================================================================
# Complete
# ==============================================================================
section "Analysis Complete"

echo ""
if [[ ${#FAILED_MODULES[@]} -gt 0 ]]; then
    warn "Some modules failed: ${FAILED_MODULES[*]}"
    echo ""
fi

echo "Cached results (TOML):"
result_count=$(find "$RESULTS_DIR" -maxdepth 1 -name "*.toml" -type f 2>/dev/null | wc -l)
if [[ $result_count -gt 0 ]]; then
    find "$RESULTS_DIR" -maxdepth 1 -name "*.toml" -type f 2>/dev/null | while read -r f; do
        echo "  - $(basename "$f")"
    done
else
    echo "  (none yet)"
fi

echo ""
echo "Output files (markdown):"
output_count=$(find "$OUTPUT_DIR" -maxdepth 1 -name "*.md" -type f 2>/dev/null | wc -l)
if [[ $output_count -gt 0 ]]; then
    find "$OUTPUT_DIR" -maxdepth 1 -name "*.md" -type f 2>/dev/null | while read -r f; do
        echo "  - $(basename "$f")"
    done
else
    echo "  (none)"
fi

echo ""
echo "Wiki pages (generated from templates):"
WIKI_DIR="$PROJECT_ROOT/wiki"
wiki_count=$(find "$WIKI_DIR" -maxdepth 1 -name "*.md" -type f 2>/dev/null | wc -l)
if [[ -d "$WIKI_DIR" ]] && [[ $wiki_count -gt 0 ]]; then
    find "$WIKI_DIR" -maxdepth 1 -name "*.md" -type f 2>/dev/null | while read -r f; do
        echo "  - $(basename "$f")"
    done
else
    echo "  (none yet - create templates in templates/wiki/*.md.j2)"
fi

echo ""
echo "Tips:"
echo "  - Re-run with --force to ignore cached results"
echo "  - Run individual modules: ./scripts/analyze_<module>.py"
echo "  - Create Jinja templates in templates/wiki/ to auto-generate docs"
