# Hardware Interaction & Capture Procedures

[← Analysis Reports](SUMMARY.md)

---

Reproducible tooling and procedures for serial UART boot capture, Rockchip USB Maskrom/Loader flashing (`rkdeveloptool`), and logic analyzer SPI capture (`sigrok-cli`) on the GL.iNet Comet (GL-RM1).

**Platform:** Rockchip RV1126 (ARMv7 Cortex-A7, eMMC) <!-- cite: results/rkfw.toml#chip_id_ascii -->
**Nix Environment:** `picocom` (all platforms), `rkdeveloptool` + `sigrok-cli` (Linux) via `nix develop`

---

## 1. Serial UART Console Capture

### Parameters

From static analysis of the shipped U-Boot environment and kernel device tree:

- **Baud rate:** `1500000` (8N1, no flow control) <!-- cite: results/uboot.toml#environment_variables -->
- **Voltage level:** 3.3V TTL (standard Rockchip RV1126 UART2 debug console at `serial2 = "/serial@ff570000"`) <!-- cite: results/device_trees.toml#device_trees -->
- **Boot delay:** `bootdelay=1` (1-second window to interrupt U-Boot over UART) <!-- cite: results/uboot.toml#boot_commands -->

> **Hardware adapter note:** Ensure your USB-UART bridge supports 1.5 Mbps cleanly (e.g., FT232RL/FT2232H, CP2102N, or CH343; older PL2303 adapters often corrupt 1.5 Mbps traffic).

### Automated Capture & Structured Parsing

```bash
# Dry-run check (no hardware required)
nix develop --command ./scripts/hardware/capture_boot_log.sh --device /dev/ttyUSB0 --dry-run

# Capture 90 seconds of full U-Boot -> Linux -> init output at 1500000 baud
nix develop --command ./scripts/hardware/capture_boot_log.sh \
  --device /dev/ttyUSB0 --baud 1500000 --timeout 90 --output output/boot.log

# Parse captured log into structured TOML and cross-reference static results
nix develop --command uv run python3 scripts/hardware/analyze_boot_log.py \
  output/boot.log --write
```

[analyze_boot_log.py](../../scripts/hardware/analyze_boot_log.py) extracts:
- U-Boot version banner and boot mode (`normal`, `recovery`, etc.)
- FIT load addresses (`Kernel`, `FDT`, `Ramdisk`, `OP-TEE`)
- Linux version banner, `Kernel command line:`, and `OF: fdt: Machine model`
- Mounted root filesystem type and device node
- Loaded kernel modules and started init services
- Automatic cross-check flags against `results/uboot.toml` and `results/rootfs.toml`

---

## 2. Rockchip USB Maskrom & `rkdeveloptool`

### Verification & Backup Procedure (Linux)

On Linux, `rkdeveloptool` is bundled in `nix develop`:

```bash
# 1. Verify Maskrom/Loader enumeration (expected Rockchip RV1126 USB ID: 2207:110b)
nix develop --command rkdeveloptool ld

# 2. If in Maskrom mode, upload the extracted MiniLoaderAll.bin (289,102 bytes)
nix develop --command rkdeveloptool db output/MiniLoaderAll.bin

# 3. Read flash ID and GPT partition table (verify against results/rkfw.toml)
nix develop --command rkdeveloptool rfi
nix develop --command rkdeveloptool ppt

# 4. ALWAYS back up the 1 MiB factory partition (sector 0x00318000, count 0x800) first
nix develop --command rkdeveloptool rl 0x00318000 0x00000800 output/factory-backup.bin
```

> **Safety reminder:** Never erase or overwrite the `factory` partition at sector `0x00318000` (`0x00000800` sectors = 1 MiB) before backing it up; it holds unique per-unit calibration/identity data <!-- cite: results/rkfw.toml#gpt_partitions -->.

---

## 3. Logic Analyzer Capture (`sigrok-cli` / Kingst LA5016)

For inspecting SPI/I2C bus traffic (e.g., external SPI flash, LT6911C I2C bus initialization, or boot timing), `sigrok-cli` is included in the Linux `nix develop` shell:

```bash
# Dry-run check (no hardware required)
nix develop --command ./scripts/hardware/capture_spi_flash.sh --dry-run

# Verify logic analyzer detection
nix develop --command sigrok-cli --scan

# Capture 5 seconds of SPI traffic at 24 MHz and decode MOSI/MISO frames
nix develop --command ./scripts/hardware/capture_spi_flash.sh \
  --driver kingst-la2016 --samplerate 24M --time 5000 --output output/spi-boot
```

### Kingst LA5016 Notes

- In `libsigrok`, the Kingst LA5016 uses the `kingst-la2016` driver (which requires extracting Kingst's USB firmware blobs into sigrok's firmware directory if not pre-installed).
- Generic Cypress FX2LP 8-channel analyzers work out of the box with `--driver fx2lafw`.
- Because the RM1 boots primarily from eMMC (see GPT layout in [custom-firmware-feasibility.md](custom-firmware-feasibility.md)), logic analyzer capture is most useful for verifying LT6911C I2C register traffic and ATX MCU USB/UART timing.
