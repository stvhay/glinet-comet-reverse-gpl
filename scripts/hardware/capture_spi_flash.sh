#!/usr/bin/env bash
# Capture and decode SPI flash transactions using sigrok-cli.
#
# Supports Kingst LA5016 (sigrok driver: kingst-la2016) and generic FX2 logic
# analyzers (fx2lafw). Outputs raw .sr capture and decoded SPI protocol log.
#
# Usage:
#   ./scripts/hardware/capture_spi_flash.sh [--driver kingst-la2016]
#                                           [--samplerate 24M] [--time 5000]
#                                           [--output output/spi-capture] [--dry-run]

set -euo pipefail

DRIVER="kingst-la2016"
SAMPLERATE="24M"
TIME_MS="5000"
CHANNELS="D0=CLK,D1=MOSI,D2=MISO,D3=CS"
OUT_PREFIX="output/spi-capture-$(date -u +%Y%m%dT%H%M%SZ)"
DRY_RUN=0

usage() {
    cat << 'EOF'
Usage: capture_spi_flash.sh [OPTIONS]

Capture and decode SPI bus traffic with sigrok-cli during boot or flash ops.

Options:
  --driver NAME       sigrok driver (default: kingst-la2016; alt: fx2lafw)
  --samplerate RATE   Sample rate (default: 24M)
  --time MS           Capture window in milliseconds (default: 5000)
  --channels SPEC     Channel map (default: D0=CLK,D1=MOSI,D2=MISO,D3=CS)
  --output PREFIX     Output file prefix without extension
  --dry-run           Print sigrok-cli commands without capturing
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --driver|--samplerate|--time|--channels|--output)
            if [[ $# -lt 2 ]]; then
                echo "Error: $1 requires a value" >&2
                usage >&2
                exit 1
            fi
            case "$1" in
                --driver) DRIVER="$2" ;;
                --samplerate) SAMPLERATE="$2" ;;
                --time) TIME_MS="$2" ;;
                --channels) CHANNELS="$2" ;;
                --output) OUT_PREFIX="$2" ;;
            esac
            shift 2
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

SR_FILE="${OUT_PREFIX}.sr"
TXT_FILE="${OUT_PREFIX}.spi.txt"

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[DRY-RUN] mkdir -p $(dirname "$OUT_PREFIX")"
    echo "[DRY-RUN] sigrok-cli --driver $DRIVER --config samplerate=$SAMPLERATE --channels $CHANNELS --time $TIME_MS -o $SR_FILE"
    echo "[DRY-RUN] sigrok-cli -i $SR_FILE -P spi:clk=CLK:mosi=MOSI:miso=MISO:cs=CS -A spi=mosi-data:miso-data > $TXT_FILE"
    exit 0
fi

if ! command -v sigrok-cli >/dev/null 2>&1; then
    echo "Error: sigrok-cli not found. On Linux, enter nix develop first." >&2
    exit 1
fi

mkdir -p "$(dirname "$OUT_PREFIX")"
echo "Capturing SPI via $DRIVER at $SAMPLERATE for ${TIME_MS}ms -> $SR_FILE"
sigrok-cli \
    --driver "$DRIVER" \
    --config "samplerate=$SAMPLERATE" \
    --channels "$CHANNELS" \
    --time "$TIME_MS" \
    -o "$SR_FILE"

echo "Decoding SPI transactions -> $TXT_FILE"
sigrok-cli \
    -i "$SR_FILE" \
    -P "spi:clk=CLK:mosi=MOSI:miso=MISO:cs=CS" \
    -A "spi=mosi-data:miso-data" > "$TXT_FILE"

echo "Capture and decode complete: $SR_FILE, $TXT_FILE"
