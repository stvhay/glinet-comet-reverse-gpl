#!/usr/bin/env bash
# Reproducible GL-RM1 firmware build orchestrator (Tier 3 build reproduction).
#
# Prepares reconstructed defconfig fragments, overlays clean-room DIY kernel
# drivers/DTSI from diy/kernel/, and executes or dry-runs kernel, U-Boot, and
# Buildroot build stages against the cached public SDK.
#
# Usage:
#   ./scripts/build_firmware.sh [--sdk-dir DIR] [--stage all|kernel|buildroot|uboot]
#                               [--dry-run] [--check]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SDK_DIR="${SDK_CACHE_DIR:-$HOME/.cache/glinet-comet-re/sdk}"
OUT_DIR="${BUILD_OUT_DIR:-$PROJECT_ROOT/output/reconstructed-build}"
STAGE="all"
DRY_RUN=0
CHECK_ONLY=0

usage() {
    cat << 'EOF'
Usage: build_firmware.sh [OPTIONS]

Orchestrate GL-RM1 firmware build reproduction from public sources + diy/ parity patches.

Options:
  --sdk-dir DIR     SDK cache directory (default: ~/.cache/glinet-comet-re/sdk)
  --out-dir DIR     Output directory for fragments/logs (default: output/reconstructed-build)
  --stage STAGE     Stage to run: all, kernel, buildroot, uboot (default: all)
  --check           Verify prerequisites, SDK checkouts, and DIY overlays without building
  --dry-run         Generate defconfig fragments and print build commands without compiling
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --sdk-dir|--out-dir|--stage)
            if [[ $# -lt 2 ]]; then
                echo "Error: $1 requires a value" >&2
                usage >&2
                exit 1
            fi
            case "$1" in
                --sdk-dir) SDK_DIR="$2" ;;
                --out-dir) OUT_DIR="$2" ;;
                --stage) STAGE="$2" ;;
            esac
            shift 2
            ;;
        --check)
            CHECK_ONLY=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

case "$STAGE" in
    all|kernel|buildroot|uboot) ;;
    *)
        echo "Invalid --stage: $STAGE (expected all|kernel|buildroot|uboot)" >&2
        exit 1
        ;;
esac

echo "=== GL-RM1 Build Reproduction ==="
echo "SDK dir   : $SDK_DIR"
echo "Out dir   : $OUT_DIR"
echo "Stage     : $STAGE"
echo ""

# Step 1: Generate reconstructed defconfig fragments from committed results/*.toml
FRAG_DIR="$OUT_DIR/defconfigs"
mkdir -p "$FRAG_DIR"
uv run python3 "$PROJECT_ROOT/scripts/reconstruct_build_config.py" \
    --results-dir "$PROJECT_ROOT/results" \
    --write-defconfigs "$FRAG_DIR" >/dev/null
echo "[OK] Generated reconstructed defconfig fragments in $FRAG_DIR"

check_path() {
    local label="$1"
    local path="$2"
    if [[ -e "$path" ]]; then
        echo "[OK] $label: $path"
        return 0
    else
        echo "[MISSING] $label: $path"
        return 1
    fi
}

missing=0
check_path "DIY parity DTSI" "$PROJECT_ROOT/diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi" || missing=1
check_path "DIY lt6911c driver" "$PROJECT_ROOT/diy/kernel/drivers/media/i2c/lt6911c.c" || missing=1
check_path "DIY gl_hw_info driver" "$PROJECT_ROOT/diy/kernel/drivers/misc/gl_hw_info.c" || missing=1
check_path "SDK OpenSDK repo" "$SDK_DIR/glkvm-opensdk-rv1126" || missing=1
check_path "SDK kernel-4.19 repo" "$SDK_DIR/kernel-4.19" || missing=1
check_path "SDK buildroot-2018 repo" "$SDK_DIR/buildroot-2018" || missing=1

if [[ "$CHECK_ONLY" -eq 1 ]]; then
    if [[ "$missing" -ne 0 ]]; then
        echo ""
        echo "One or more SDK repos are missing. Run ./scripts/setup_sdk.sh first."
        exit 1
    fi
    echo ""
    echo "All build prerequisites present."
    exit 0
fi

run_cmd() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "[DRY-RUN] $*"
    else
        "$@"
    fi
}

if [[ "$STAGE" == "all" || "$STAGE" == "kernel" ]]; then
    echo ""
    echo "--- Stage: kernel (4.19.111 ARMv7 + diy/kernel parity overlay) ---"
    run_cmd cp "$PROJECT_ROOT/diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi" "$SDK_DIR/kernel-4.19/arch/arm/boot/dts/"
    run_cmd cp "$PROJECT_ROOT/diy/kernel/drivers/media/i2c/lt6911c.c" "$SDK_DIR/kernel-4.19/drivers/media/i2c/"
    run_cmd cp "$PROJECT_ROOT/diy/kernel/drivers/misc/gl_hw_info.c" "$SDK_DIR/kernel-4.19/drivers/misc/"
    run_cmd make -C "$SDK_DIR/kernel-4.19" ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- rv1126_gl_rm1_defconfig
    run_cmd "$SDK_DIR/kernel-4.19/scripts/kconfig/merge_config.sh" -m -O "$SDK_DIR/kernel-4.19" \
        "$SDK_DIR/kernel-4.19/.config" "$FRAG_DIR/rv1126_gl_rm1_reconstructed_defconfig"
    run_cmd make -C "$SDK_DIR/kernel-4.19" ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- olddefconfig
    run_cmd make -C "$SDK_DIR/kernel-4.19" ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- -j"$(nproc 2>/dev/null || echo 4)" zImage rv1126-gl-rm1.dtb
fi

if [[ "$STAGE" == "all" || "$STAGE" == "buildroot" ]]; then
    echo ""
    echo "--- Stage: buildroot (2018.02-rc3) ---"
    run_cmd make -C "$SDK_DIR/buildroot-2018" rockchip_rv1126_rv1109_gl_rm1_defconfig
    run_cmd make -C "$SDK_DIR/buildroot-2018"
fi

if [[ "$STAGE" == "all" || "$STAGE" == "uboot" ]]; then
    echo ""
    echo "--- Stage: uboot (2017.09 RV1126) ---"
    run_cmd make -C "$SDK_DIR/glkvm-opensdk-rv1126" uboot
fi
