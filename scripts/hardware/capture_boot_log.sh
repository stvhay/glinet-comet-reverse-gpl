#!/usr/bin/env bash
# Capture GL.iNet Comet (GL-RM1) UART boot log over USB-serial adapter.
#
# Default baud rate is 1500000 (Rockchip RV1126 standard, verified in
# results/uboot.toml#environment_variables: baudrate=1500000).
#
# Usage:
#   ./scripts/hardware/capture_boot_log.sh --device /dev/ttyUSB0 [--baud 1500000]
#                                          [--timeout 90] [--output output/boot.log]
#                                          [--dry-run]

set -euo pipefail

DEVICE=""
BAUD=1500000
TIMEOUT_SEC=90
OUTPUT="output/boot-capture-$(date -u +%Y%m%dT%H%M%SZ).log"
DRY_RUN=0

usage() {
    cat << 'EOF'
Usage: capture_boot_log.sh --device DEV [OPTIONS]

Capture serial console boot log from a GL.iNet Comet (GL-RM1) via USB-UART.

Options:
  --device DEV      Serial device path (e.g., /dev/ttyUSB0 or /dev/cu.usbserial-*)
  --baud RATE       UART baud rate (default: 1500000)
  --timeout SEC     Capture duration in seconds (default: 90)
  --output FILE     Output log path (default: output/boot-capture-<timestamp>.log)
  --dry-run         Print capture command without opening the serial port
  -h, --help        Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --device|--baud|--timeout|--output)
            if [[ $# -lt 2 ]]; then
                echo "Error: $1 requires a value" >&2
                usage >&2
                exit 1
            fi
            case "$1" in
                --device) DEVICE="$2" ;;
                --baud) BAUD="$2" ;;
                --timeout) TIMEOUT_SEC="$2" ;;
                --output) OUTPUT="$2" ;;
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

if [[ -z "$DEVICE" ]]; then
    echo "Error: --device is required" >&2
    usage >&2
    exit 1
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[DRY-RUN] mkdir -p $(dirname "$OUTPUT")"
    echo "[DRY-RUN] timeout ${TIMEOUT_SEC}s picocom --baud $BAUD --databits 8 --parity n --stopbits 1 --noreset --logfile $OUTPUT $DEVICE"
    exit 0
fi

if [[ ! -c "$DEVICE" ]]; then
    echo "Error: serial device not found or not a character device: $DEVICE" >&2
    exit 1
fi

if ! command -v picocom >/dev/null 2>&1; then
    echo "Error: picocom not found. Enter nix develop first." >&2
    exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"
echo "Capturing $DEVICE at ${BAUD} baud for ${TIMEOUT_SEC}s -> $OUTPUT"
echo "Power-cycle the GL-RM1 now..."
timeout "${TIMEOUT_SEC}s" picocom \
    --baud "$BAUD" \
    --databits 8 \
    --parity n \
    --stopbits 1 \
    --noreset \
    --logfile "$OUTPUT" \
    "$DEVICE" </dev/null || true

echo "Capture finished: $OUTPUT"
echo "Parse with: uv run python3 scripts/hardware/analyze_boot_log.py $OUTPUT"
