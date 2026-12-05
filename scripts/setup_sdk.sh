#!/usr/bin/env bash
# Assemble GL.iNet Comet (GL-RM1) RV1126 SDK sources from public repositories.
#
# Idempotently clones/verifies GL.iNet's published OpenSDK, kernel-4.19, and
# buildroot-2018 repositories into a local cache directory and checks commit
# alignment against results/bsp_repos.toml.
#
# Usage:
#   ./scripts/setup_sdk.sh [--cache-dir DIR] [--dry-run] [--status]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SDK_CACHE_DIR="${SDK_CACHE_DIR:-$HOME/.cache/glinet-comet-re/sdk}"
DRY_RUN=0
STATUS_ONLY=0

# Public source repositories tracked in results/bsp_repos.toml
OPENSDK_URL="https://github.com/gl-inet/glkvm-opensdk-rv1126.git"
KERNEL_URL="https://github.com/gl-inet/kernel-4.19.git"
BUILDROOT_URL="https://github.com/gl-inet/buildroot-2018.git"

usage() {
    cat << 'EOF'
Usage: setup_sdk.sh [OPTIONS]

Assemble public Rockchip RV1126 / GL-RM1 SDK repositories into a local cache.

Options:
  --cache-dir DIR   Target directory (default: ~/.cache/glinet-comet-re/sdk)
  --dry-run         Print clone/checkout actions without touching disk or network
  --status          Report checkout status of cached SDK repositories
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --cache-dir)
            if [[ $# -lt 2 ]]; then
                echo "Error: --cache-dir requires a directory argument" >&2
                usage >&2
                exit 1
            fi
            SDK_CACHE_DIR="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --status)
            STATUS_ONLY=1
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

clone_or_check() {
    local name="$1"
    local url="$2"
    local expected_commit="$3"
    local dest="$SDK_CACHE_DIR/$name"

    if [[ "$STATUS_ONLY" -eq 1 ]]; then
        if [[ -d "$dest/.git" ]]; then
            local rev
            rev="$(git -C "$dest" rev-parse HEAD 2>/dev/null || echo unknown)"
            if [[ -n "$expected_commit" && "$rev" == "$expected_commit" ]]; then
                echo "[PRESENT] $name ($dest) @ ${rev:0:12} (matches pinned)"
            else
                echo "[PRESENT] $name ($dest) @ ${rev:0:12} (pinned: ${expected_commit:0:12})"
            fi
        else
            echo "[MISSING] $name ($dest)"
        fi
        return 0
    fi

    if [[ -d "$dest/.git" ]]; then
        echo "[SKIP] $name already present at $dest"
        return 0
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "[DRY-RUN] git clone --depth 1 $url $dest"
        return 0
    fi

    mkdir -p "$SDK_CACHE_DIR"
    echo "[CLONE] $name -> $dest"
    git clone --depth 1 "$url" "$dest"
}

echo "GL.iNet Comet (GL-RM1) SDK Assembly"
echo "  Project root : $PROJECT_ROOT"
echo "  SDK cache    : $SDK_CACHE_DIR"
echo "  DIY overlay  : $PROJECT_ROOT/diy/kernel"
echo ""

clone_or_check "glkvm-opensdk-rv1126" "$OPENSDK_URL" "048e45c4e9f00514993f19fb38cbf56fe2f6e674"
clone_or_check "kernel-4.19" "$KERNEL_URL" "205a688f5b806c8e1795ca94a9717e557ba2b474"
clone_or_check "buildroot-2018" "$BUILDROOT_URL" "931056d024903a74c6adb669d88d56cf0165123b"

if [[ "$STATUS_ONLY" -eq 0 && "$DRY_RUN" -eq 0 ]]; then
    echo ""
    echo "SDK assembly complete. Run ./scripts/build_firmware.sh --check to verify build inputs."
fi
