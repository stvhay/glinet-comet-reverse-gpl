# SDK Assembly & Build Configuration Reconstruction

[← Analysis Reports](SUMMARY.md)

---

Reproducible mapping of GL.iNet Comet (GL-RM1) shipped firmware artifacts to public Rockchip RV1126 / GL.iNet source repositories, reconstructed build configurations, and remaining upstream source gaps.

**Firmware:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/binwalk.toml#firmware_file -->
**Sources:**
- [scripts/reconstruct_build_config.py](../../scripts/reconstruct_build_config.py) → [results/config_reconstruction.toml](../../results/config_reconstruction.toml)
- [scripts/setup_sdk.sh](../../scripts/setup_sdk.sh)
- [scripts/build_firmware.sh](../../scripts/build_firmware.sh)

---

## Firmware-to-SDK Component Mapping

| Component | Shipped Firmware Evidence | Public Source Repository | Pinned Commit / Defconfig |
|-----------|---------------------------|--------------------------|---------------------------|
| **OpenSDK** | Rockchip RV1126 build framework | `https://github.com/gl-inet/glkvm-opensdk-rv1126` <!-- cite: results/config_reconstruction.toml#opensdk_repo_url --> | `048e45c4e9f00514993f19fb38cbf56fe2f6e674` <!-- cite: results/config_reconstruction.toml#opensdk_commit --> |
| **Linux Kernel** | `4.19.111` (Linaro GCC `6.3.1`, `ikconfig_embedded = false`) <!-- cite: results/config_reconstruction.toml#kernel_version_banner, results/config_reconstruction.toml#kernel_toolchain_version, results/config_reconstruction.toml#kernel_ikconfig_embedded --> | `https://github.com/gl-inet/kernel-4.19` <!-- cite: results/config_reconstruction.toml#kernel_repo_url --> | `205a688f5b806c8e1795ca94a9717e557ba2b474`, `arch/arm/configs/rv1126_gl_rm1_defconfig` <!-- cite: results/config_reconstruction.toml#kernel_commit, results/config_reconstruction.toml#kernel_base_defconfig --> |
| **Buildroot** | `2018.02-rc3-gd56bbacb` (glibc `2.28`, BusyBox config exact match) <!-- cite: results/config_reconstruction.toml#buildroot_version, results/config_reconstruction.toml#buildroot_glibc_version, results/config_reconstruction.toml#buildroot_busybox_exact_match --> | `https://github.com/gl-inet/buildroot-2018` <!-- cite: results/config_reconstruction.toml#buildroot_repo_url --> | `931056d024903a74c6adb669d88d56cf0165123b`, `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` <!-- cite: results/config_reconstruction.toml#buildroot_commit, results/config_reconstruction.toml#buildroot_base_defconfig --> |
| **U-Boot** | `U-Boot 2017.09-gfd8bfa2acd-dirty #vscode` (board `evb_rv1126`, baud `1500000`, `httpd` recovery) <!-- cite: results/config_reconstruction.toml#uboot_version, results/config_reconstruction.toml#uboot_board, results/config_reconstruction.toml#uboot_baudrate, results/config_reconstruction.toml#uboot_httpd_recovery --> | Bundled in OpenSDK / Rockchip RV1126 U-Boot fork | Git short SHA `fd8bfa2acd` <!-- cite: results/config_reconstruction.toml#uboot_git_commit --> |

---

## Reconstructed Build Configuration (22 Options)

Because `CONFIG_IKCONFIG` is disabled in the shipped kernel (`ikconfig_embedded = false`), required configuration symbols are reconstructed directly from binary evidence across `results/*.toml` <!-- cite: results/config_reconstruction.toml#kernel_ikconfig_embedded, results/config_reconstruction.toml#reconstructed_option_count, results/config_reconstruction.toml#options -->:

### Kernel (`arch/arm/configs/rv1126_gl_rm1_defconfig` overlay)

| Symbol | Value | Evidence |
|--------|-------|----------|
| `CONFIG_SMP` | `y` | `rootfs.toml#kernel_vermagic` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_PREEMPT` | `y` | `rootfs.toml#kernel_vermagic` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_MODULE_UNLOAD` | `y` | `rootfs.toml#kernel_vermagic` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_IKCONFIG` | `n` | `kernel_upstream.toml#ikconfig_embedded` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_BCMDHD` | `m` | `rootfs.toml#kernel_modules` (`bcmdhd.ko`) <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_GL_HW_INFO` | `y` | `kernel_drivers.toml#gl_hw_info_function_count` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_VIDEO_LT6911C` | `y` | `kernel_drivers.toml#lt6911c_custom_function_count` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_VIDEO_LT6911UXC` | `y` | `kernel_drivers.toml#lt6911uxc_function_count` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_USB_CONFIGFS` | `y` | `usb_hid.toml#configfs_mount` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_USB_CONFIGFS_F_HID` | `y` | `usb_hid.toml#hid_type` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_USB_CONFIGFS_MASS_STORAGE` | `y` | `usb_hid.toml#msd_type` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_USB_CONFIGFS_F_FS` | `y` | `usb_hid.toml#functionfs_dir` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_USB_ACM` | `y` | `atx_control.toml#serial_device` <!-- cite: results/config_reconstruction.toml#options --> |

### Buildroot (`configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` overlay)

| Symbol | Value | Evidence |
|--------|-------|----------|
| `BR2_PACKAGE_BUSYBOX` | `y` | `rootfs.toml#busybox_found` <!-- cite: results/config_reconstruction.toml#options --> |
| `BR2_PACKAGE_FFMPEG` | `y` | `buildroot_upstream.toml#ffmpeg_rkmpp_enabled` <!-- cite: results/config_reconstruction.toml#options --> |
| `BR2_PACKAGE_ROCKCHIP_MPP` | `y` | `buildroot_upstream.toml#ffmpeg_rkmpp_enabled` <!-- cite: results/config_reconstruction.toml#options --> |
| `BR2_PACKAGE_ROCKCHIP_RGA` | `y` | `buildroot_upstream.toml#ffmpeg_librga_enabled` <!-- cite: results/config_reconstruction.toml#options --> |
| `BR2_PACKAGE_USTREAMER` | `y` | `buildroot_upstream.toml#ustreamer_shipped_version` <!-- cite: results/config_reconstruction.toml#options --> |

### U-Boot (`evb_rv1126` overlay)

| Symbol | Value | Evidence |
|--------|-------|----------|
| `CONFIG_FIT` | `y` | `uboot.toml#boot_commands` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_BOOTDELAY` | `1` | `uboot.toml#boot_commands` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_CMD_HTTPD` | `y` | `uboot.toml#httpd_server` <!-- cite: results/config_reconstruction.toml#options --> |
| `CONFIG_BAUDRATE` | `1500000` | `uboot.toml#environment_variables` <!-- cite: results/config_reconstruction.toml#options --> |

---

## Remaining Public Source Gaps (6 Gaps)

Each discrepancy between GL.iNet's published repositories and the shipped firmware is tracked explicitly alongside its clean-room workaround <!-- cite: results/config_reconstruction.toml#build_gap_count, results/config_reconstruction.toml#gaps -->:

| Component | Gap | Status | Clean-Room / DIY Workaround |
|-----------|-----|--------|-----------------------------|
| `kernel` | `lt6911c` | Missing from `gl-inet/kernel-4.19` | [diy/kernel/drivers/media/i2c/lt6911c.c](../../diy/kernel/drivers/media/i2c/lt6911c.c) <!-- cite: results/config_reconstruction.toml#gaps --> |
| `kernel` | `gl_hw_info` | Missing from `gl-inet/kernel-4.19` | [diy/kernel/drivers/misc/gl_hw_info.c](../../diy/kernel/drivers/misc/gl_hw_info.c) <!-- cite: results/config_reconstruction.toml#gaps --> |
| `kernel` | `rv1126-gl-rm1.dts` parity | Upstream DTS drifts from shipped DTB | [diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi](../../diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi) <!-- cite: results/config_reconstruction.toml#gaps --> |
| `buildroot` | `ustreamer` RV1126 backend | Missing from `gl-inet/buildroot-2018` | [docs/diy/ustreamer-rv1126-spec.md](../diy/ustreamer-rv1126-spec.md) <!-- cite: results/config_reconstruction.toml#gaps --> |
| `buildroot` | `ffmpeg` RKMPP enablement | Disabled in published RM1 defconfig | Enable `BR2_PACKAGE_FFMPEG` + RKMPP/RGA in reconstructed defconfig <!-- cite: results/config_reconstruction.toml#gaps --> |
| `uboot` | `pepe2k/u-boot_mod` `httpd` recovery | Custom recovery server in shipped U-Boot | Use Rockchip RV1126 U-Boot 2017.09 + optional `httpd` recovery patch <!-- cite: results/config_reconstruction.toml#gaps --> |

---

## Quick Start

```bash
# 1. Inspect SDK clone actions (idempotent)
./scripts/setup_sdk.sh --dry-run
./scripts/setup_sdk.sh

# 2. Regenerate TOML + defconfig fragments
nix develop --command uv run python3 scripts/reconstruct_build_config.py \
  --write --write-defconfigs output/reconstructed-build/defconfigs

# 3. Verify prerequisites and dry-run build stages
nix develop --command ./scripts/build_firmware.sh --dry-run
```
