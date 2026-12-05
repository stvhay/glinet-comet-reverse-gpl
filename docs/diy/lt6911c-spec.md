# Clean-Room Specification: GL.iNet Custom `lt6911c` HDMI-to-MIPI-CSI V4L2 Driver

**Status:** Complete hardware, I2C register, V4L2 mode, and sysfs specification derived from shipped `vmlinux`.
**Target Kernel:** Linux 4.19.111 (`gl-inet/kernel-4.19`, Rockchip RV1126 / GL-RM1). <!-- cite: results/rootfs.toml#kernel_version -->
**Evidence Source:** Automated `kallsyms` + ARM32 `BL`/`MOVW`/`MOVT` + `.rodata` extraction from shipped v1.7.2 `vmlinux` (`scripts/analyze_kernel_drivers.py` → `results/kernel_drivers.toml`). <!-- cite: results/kernel_drivers.toml#kallsyms_symbol_count -->

---

## 1. Purpose & Key Discovery

The shipped GL-RM1 kernel actually compiles in **two** distinct Lontium LT6911 drivers, neither of which has C source in `gl-inet/kernel-4.19`: <!-- cite: results/kernel_upstream.toml#missing_driver_count -->
1. **GL.iNet custom `lt6911c` (active on GL-RM1):** 29 functions (`7,536` bytes total), matches `compatible = "lontium, lt6911"` (note the space) bound to `lt6911@2b` on I2C bus 1 (`1-002b`). <!-- cite: results/kernel_drivers.toml#lt6911c_custom_function_count --> <!-- cite: results/kernel_drivers.toml#lt6911c_custom_total_bytes -->
2. **Rockchip/Lontium `lt6911uxc` (compiled in, unused by RM1 DTB):** 30 functions (`7,496` bytes total), matches `compatible = "lontium,lt6911c"`. <!-- cite: results/kernel_drivers.toml#lt6911uxc_function_count --> <!-- cite: results/kernel_drivers.toml#lt6911uxc_total_bytes -->

This specification documents the active **GL.iNet custom `lt6911c`** driver (version `v1.0.1`) so a clean-room GPL-2.0 V4L2 subdevice driver can be reconstructed for `gl-inet/kernel-4.19` without waiting on upstream.

---

## 2. Device Tree Binding (`lt6911@2b`)

Already present in `gl-inet/kernel-4.19`'s `arch/arm/boot/dts/rv1126-gl-rm1.dts` (and identical in shipped v1.7.2 DTB; note that `/rkcif_mipi_lvds`, `/rkcif_mipi_lvds_sditf`, and `/rkcif_dvp` must be enabled via `diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi` for video capture to bind): <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->

- **Compatible:** `"lontium, lt6911"` (I2C bus 1, address `0x2b`, referenced by `/gl_hw/hdmipatch = "1-002b"`) <!-- cite: results/kernel_upstream.toml#missing_compatibles -->
- **Clocks:** `xvclk`
- **Regulators:** `avdd-supply`, `dovdd-supply`, `dvdd-supply`
- **GPIOs:**
  - `reset-gpios` — chip reset control
  - `pwdn-gpios` — power-down pin
  - `resolution-gpios` — edge-triggered interrupt (`gpiod_to_irq`, threaded IRQ name `"lt6911c_res_change"`) queueing `lt6911c_resolution_work_handler`
  - `hotplug-gpios` — HDMI 5V/HPD status pin read by `show_hotplug_status`
- **Pinctrl states:** `"rockchip,camera_default"`, `"rockchip,camera_sleep"`
- **Rockchip camera module metadata:** `rockchip,camera-module-index`, `rockchip,camera-module-facing`, `rockchip,camera-module-name`, `rockchip,camera-module-lens-name`, optional `rockchip,camera-hdr-mode`

---

## 3. Sysfs Interface (`/sys/bus/i2c/devices/1-002b/*`) <!-- cite: results/kernel_drivers.toml#lt6911c_sysfs_attributes -->

All 8 custom `struct device_attribute` entries recovered directly from `.rodata` (`results/kernel_drivers.toml#lt6911c_sysfs_attributes`): <!-- cite: results/kernel_drivers.toml#lt6911c_sysfs_attributes -->

| Sysfs File | Mode | `show` Handler | `store` Handler | Output / Behavior |
|---|---|---|---|---|
| `version` | `0444` | `show_firmware_version` | `NULL` | Formats 5-byte LT6911C firmware version as `"%x.%x.%x.%x.%x\n"` |
| `resolution` | `0444` | `show_resolution_info` | `NULL` | `"no signal\n"` or `"%dx%d@%d\n"` (`width`, `height`, `fps`) |
| `hotplug_status` | `0444` | `show_hotplug_status` | `NULL` | Reads `hotplug-gpios` via `gpiod_get_value` → `"%d\n"` or `"error\n"` |
| `audio_present` | `0444` | `show_audio_present` | `NULL` | Reports `"1\n"` / `"0\n"` audio lock status |
| `audio_mute` | `0444` | `show_audio_mute` | `NULL` | Reports `"1\n"` / `"0\n"` audio mute status |
| `audio_sampling_rate` | `0444` | `show_audio_sampling_rate` | `NULL` | Reports detected audio sample rate in Hz (`"%d\n"`) |
| `reset` | `0200` | `NULL` | `set_reset_status` | Parses int via `kstrtoint` and pulses `lt6911c_reset()` |
| `cam_s_cg` | `0200` | `NULL` | `set_conversion_gain_status` | Parses `0` (LCG) / `1` (HCG) conversion gain state |

---

## 4. Supported V4L2 Capture Modes (`supported_modes[]`)

All 6 discrete modes extracted from `vmlinux` (`results/kernel_drivers.toml#lt6911c_supported_modes`): <!-- cite: results/kernel_drivers.toml#lt6911c_supported_modes -->

| Mode | Resolution | FPS | `hts` (htotal) | `vts` (vtotal) | HDR Mode |
|---:|---|---:|---:|---:|---:|
| 0 | `3840x2160` | 30 | 4400 | 2250 | 0 |
| 1 | `2560x1440` | 60 | 3300 | 1500 | 0 |
| 2 | `1920x1080` | 60 | 2200 | 1125 | 0 |
| 3 | `1280x720` | 60 | 1650 | 750 | 0 |
| 4 | `720x576` | 50 | 864 | 625 | 0 |
| 5 | `720x480` | 60 | 858 | 525 | 0 |

In addition to the 6 predefined modes, `lt6911c_get_timing` dynamically validates incoming resolutions (requiring width and height divisible by 4, logging `"%s: width and height must be divisible by 4\n"` or `"%s: unsupported resolution %dx%d@%d\n"`).

---

## 5. LT6911C I2C Register Protocol (Recovered from `vmlinux`)

The LT6911C uses 16-bit paged I2C registers (`high byte = bank` written to reg `0xFF`, `low byte = register offset`). External host access is gated by register `0x80EE` (`1` = host I2C control enabled, `0` = release back to LT6911C internal MCU). <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_probe -->

### 5.1 Probe Sequence (`lt6911c_probe`)
Recovered registers (`results/kernel_drivers.toml#lt6911c_i2c_registers_probe`): <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_probe -->
1. Enable regulators (`avdd`, `dovdd`, `dvdd`), clock (`xvclk`), pinctrl (`rockchip,camera_default`), pulse `lt6911c_reset()`.
2. Write `0x80EE = 0x01` (enable external I2C access). <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_probe -->
3. Read chip ID from `0xA000` (high byte) and `0xA001` (low byte); expected chip ID `0x1605` (or `0x0516` byte-swapped). <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_probe -->
4. Read 5-byte firmware version and log `"Firmware Version: %x.%x.%x.%x.%x\n"`.
5. Write `0x80EE = 0x00` (release I2C control to internal MCU). <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_probe -->
6. Register V4L2 subdev (`v4l2_i2c_subdev_init`, `v4l2_async_register_subdev_sensor_common`), create the 8 sysfs attributes via `device_create_file`, and request threaded IRQ `"lt6911c_res_change"` on `resolution-gpios`.

### 5.2 Timing & Audio Readout (`lt6911c_get_timing`)
Recovered register sequence (`results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing`): <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->

| Register(s) | Operation | Purpose |
|---|---|---|
| `0x80EE` | Write `0x01` | Enable host I2C control | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD211` | Read | Signal / video lock status (`"0xD211 is %x\n"`) | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xA034` | Write `0x21` | Select audio/clock measurement bank | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xB8B1`, `0xB8B2`, `0xB8B3` | Read (24-bit) | Pixel clock / audio sample-rate counter | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD283` | Write `0x11` | Latch video timing counters | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD289`, `0xD28A` | Read (16-bit) | Horizontal total (`htotal`) | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD29E`, `0xD29F` | Read (16-bit) | Vertical total (`vtotal`) | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD28B`, `0xD28C` | Read (16-bit) | Horizontal active (`hactive`) | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD296`, `0xD297` | Read (16-bit) | Vertical active (`vactive`) | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD294`, `0xD295`, `0xD286` | Read | Horizontal porch / sync parameters | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD29C`, `0xD29D`, `0xD288` | Read | Vertical front/back porch & sync | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD298`, `0xD299`, `0xD287` | Read | Sync polarity / frame timing fields | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0xD155`, `0xD157`, `0xD1F1` | Read | Audio present, audio mute, and real audio flags | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->
| `0x80EE` | Write `0x00` | Release I2C control back to LT6911C MCU | <!-- cite: results/kernel_drivers.toml#lt6911c_i2c_registers_get_timing -->

---

## 6. V4L2 Subdev Operations & Rockchip IOCTLs

Recovered from the 29-function call graph (`results/kernel_drivers.toml#lt6911c_custom_functions`): <!-- cite: results/kernel_drivers.toml#lt6911c_custom_functions -->
- **Core ops:** `lt6911c_s_power`, `lt6911c_ioctl` (handles `RKMODULE_GET_MODULE_INFO`, `RKMODULE_GET_HDR_CFG`, `RKMODULE_SET_QUICK_STREAM`), `lt6911_ioctl`
- **Video ops:** `lt6911c_s_stream`, `lt6911c_g_frame_interval`, `lt6911c_g_mbus_config`
- **Pad ops:** `lt6911c_enum_mbus_code`, `lt6911c_enum_frame_sizes`, `lt6911c_enum_frame_interval`, `lt6911c_get_fmt`, `lt6911c_set_fmt`
- **Internal ops:** `lt6911c_open`

Because this driver follows Rockchip's standard 4.19 camera sensor subdevice template (`drivers/media/i2c/lt6911uxc.c` / `ov*` sensor drivers already present in `gl-inet/kernel-4.19`), a standalone clean-room GPL-2.0 Linux 4.19 reference implementation has been created at [lt6911c.c](../../diy/kernel/drivers/media/i2c/lt6911c.c) (ready to build into `gl-inet/kernel-4.19` and validate live HDMI capture once hardware access is available).
