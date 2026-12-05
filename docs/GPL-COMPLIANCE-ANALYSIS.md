# GPL Compliance Analysis

[← Back to README](../README.md) · [Analysis Reports →](analysis/SUMMARY.md)

---

**GL.iNet has published substantial RM1 source material, but complete GPL-required corresponding source code is still missing for key components.**

The firmware contains Linux kernel 4.19.111, U-Boot 2017.09, BusyBox, and other GPL/LGPL components. <!-- cite: results/rootfs.toml#kernel_version --> Since their initial January 2026 base-BSP upload, GL.iNet updated [kernel-4.19](https://github.com/gl-inet/kernel-4.19) with an RM1 DTS and defconfig, updated [buildroot-2018](https://github.com/gl-inet/buildroot-2018) with an RM1 defconfig and `board/rockchip/` overlays, and published [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) with build scripts and bundled cross-toolchains. <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> <!-- cite: results/bsp_repos.toml#sdk_has_build_script --> However, script-verified compliance gaps remain: U-Boot 2017.09 is still completely unpublished, two compiled-in kernel drivers (`lt6911c`, `gl_hw_info`) are absent from `kernel-4.19` C sources, and the published RM1 DTS has 15 semantic property differences from shipped firmware v1.7.2. <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> See open issues: [kernel-4.19#1](https://github.com/gl-inet/kernel-4.19/issues/1), [buildroot-2018#1](https://github.com/gl-inet/buildroot-2018/issues/1). <!-- cite: results/bsp_repos.toml#kernel_issue_url --> <!-- cite: results/bsp_repos.toml#buildroot_issue_url -->

| Status | Components |
|--------|------------|
| **Not Released** | Modified **uStreamer 6.37** (GPL-3.0, custom RV1126 encoders), **U-Boot 2017.09** (`2017.09-gfd8bfa2acd-dirty`), compiled-in kernel drivers **`lt6911c`** and **`gl_hw_info`** |
| **Partially Released** | Linux kernel 4.19.111 (RM1 DTS/defconfig published, 2 drivers missing & 15 DTS diffs), Buildroot RM1 defconfig (16/42 copyleft packages match & enabled, 21 not enabled incl. `ffmpeg` & `perf`, 4 version mismatches: `janus 1.3.1`, `htop 3.3.0`, `wg 1.0.20210223`, `i2c-tools 4.3`), `glibc 2.28` (binary toolchain bundled in SDK, source/re-linking details undocumented) | <!-- cite: results/rootfs.toml#kernel_version --> <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited -->
| **Released & Verified** | KVMD application ([gl-inet/glkvm](https://github.com/gl-inet/glkvm)), **BusyBox 1.27.2** (exact `.config` match), **GNU Coreutils 8.30**, **BlueZ 5.50**, **bcmdhd** WiFi driver, OpenSDK build scripts & toolchains ([gl-inet/glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126)) | <!-- cite: results/rootfs.toml#busybox_version --> <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count -->

**Partially Released** means GL.iNet has published the base tree and RM1 board configuration, but either specific compiled-in code is missing (`lt6911c`, `gl_hw_info`), the published DTS diverges from the shipped binary (15 semantic diffs), or Buildroot recipes/defconfig omit or lag behind shipped copyleft packages (`scripts/analyze_buildroot_upstream.py`). <!-- cite: results/bsp_repos.toml#kernel_is_squashed_import --> <!-- cite: results/bsp_repos.toml#buildroot_is_squashed_import --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited -->

**Firmware:** glkvm-RM1-1.7.2-1128-1764344791.img <!-- cite: results/binwalk.toml#firmware_file -->
**SHA256:** `d232a20d7d22fd19f8d9bfa00a9cdda199bc622d016839a51745f84bf0975db6` <!-- cite: results/binwalk.toml#firmware_sha256 -->

---

## Legal Framework

### Copyleft Licenses Overview

Copyleft licenses require that derivative works be distributed under the same or compatible license terms, with source code made available. The key copyleft licenses found in this firmware are:

| License | Type | Source Disclosure Scope |
|---------|------|------------------------|
| GPL-2.0 | Strong copyleft | Entire derivative work |
| GPL-3.0 | Strong copyleft | Entire derivative work |
| LGPL-2.1 | Weak copyleft | Modified library files only |
| LGPL-3.0 | Weak copyleft | Modified library files only |
| MPL-2.0 | File-level copyleft | Modified files only |

### GNU General Public License (GPL)

The GPL requires that anyone who distributes GPL-licensed software (or a derivative work) must make the corresponding source code available to recipients under the same license terms.

**GPL v2 Section 3** states:
> You may copy and distribute the Program (or a work based on it) in object code or executable form... provided that you also do one of the following:
> a) Accompany it with the complete corresponding machine-readable source code...
> b) Accompany it with a written offer, valid for at least three years, to give any third party... a complete machine-readable copy of the corresponding source code...

### GNU Lesser General Public License (LGPL)

The LGPL allows linking with proprietary software but requires:
- Source code for the LGPL library itself (including modifications)
- Object files or source for the proprietary portions sufficient to re-link with modified library
- Clear documentation of how to exercise this right

### Mozilla Public License (MPL)

The MPL requires disclosure of modifications to MPL-licensed files, but allows combining with proprietary code in separate files.

### Obligations Summary

When distributing a product containing copyleft software, the distributor must:

1. Provide complete, corresponding source code for all copyleft components
2. Include any modifications made to copyleft software
3. Provide build instructions sufficient to reproduce the distributed binaries
4. Make source available to any recipient of the binary distribution
5. For LGPL: provide means to re-link with modified libraries

---

## GPL-Licensed Components Identified

### 1. Linux Kernel

| Property | Value |
|----------|-------|
| **Version** | 4.19.111 | <!-- cite: results/rootfs.toml#kernel_version -->
| **License** | GPL-2.0-only |
| **Evidence** | Module vermagic: `4.19.111 SMP preempt mod_unload ARMv7 p2v8` | <!-- cite: results/rootfs.toml#kernel_version -->
| **Platform** | Rockchip RV1126 (ARM Cortex-A7) |

**Source Code Status:** PARTIALLY RELEASED — [gl-inet/kernel-4.19](https://github.com/gl-inet/kernel-4.19) (commit `205a688f5b`) now includes `arch/arm/boot/dts/rv1126-gl-rm1.dts` and `arch/arm/configs/rv1126_gl_rm1_defconfig`. <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/bsp_repos.toml#kernel_rm1_defconfig_found --> However, automated comparison of the decompressed shipped `vmlinux` (`16,123,884` bytes, LZ4-legacy at `0x3efc`) and DTB against `gl-inet/kernel-4.19` (`scripts/analyze_kernel_upstream.py`) proves two compliance gaps remain: <!-- cite: results/kernel_upstream.toml#vmlinux_size --> <!-- cite: results/kernel_upstream.toml#lz4_offset -->

1. **Two compiled-in GPL-2.0 drivers are absent from `gl-inet/kernel-4.19` C sources** (`missing_driver_count = 2`): <!-- cite: results/kernel_upstream.toml#missing_driver_count -->
   - `lt6911c` / `lt6911uxc` — Lontium HDMI-to-MIPI-CSI V4L2 bridge driver (`lontium, lt6911`, `lontium,lt6911c`, `lt6911c_parse_of`, `lt6911uxc.debug`).
   - `gl_hw_info` — GL.iNet hardware/factory-data platform driver (`gl-hw-info_v1.0`, `install gl_hw_info`, `remove gl_hw_info`).
2. **15 semantic DTB property differences** exist between compiled `arch/arm/boot/dts/rv1126-gl-rm1.dts` (720 nodes) and the shipped 1.7.2 DTB (496 nodes) — notably `/rkcif_mipi_lvds`, `/rkcif_mipi_lvds_sditf`, `/rkcif_dvp`, and `/watchdog@ff680000` are `"okay"` in shipped firmware vs. `"disabled"` in GL.iNet's DTS, `/reserved-memory/isp` is `0x10000000` (256 MB) vs. `0x1000000` (16 MB), `/iommu@ffb51a00` is `"disabled"` vs. `"okay"`, and `/dwmmc@ffc50000` `max-frequency` is 150 MHz (`0x8f0d180`) vs. 200 MHz (`0xbebc200`). <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> <!-- cite: results/kernel_upstream.toml#shipped_dtb_node_count --> <!-- cite: results/kernel_upstream.toml#upstream_dtb_node_count -->

**Remaining Required Disclosure:**
- Complete C source code and Kbuild entries for compiled-in `lt6911c` / `lt6911uxc` and `gl_hw_info` drivers
- Updated `rv1126-gl-rm1.dts` / `.dtsi` sources matching the shipped v1.7.2 DTB (or the exact DTS version shipped in v1.7.2)

### 2. U-Boot Bootloader

| Property | Value |
|----------|-------|
| **Version** | 2017.09-gfd8bfa2acd-dirty |
| **License** | GPL-2.0+ |
| **Build Date** | Nov 27 2025 - 08:06:12 +0000 |
| **Evidence** | String extracted from decompressed bootloader binary |

**Source Code Status:** NOT PUBLICLY AVAILABLE — GL.iNet has not published any U-Boot source repository for the RV1126/RM1, and `u-boot/` is absent from [gl-inet/glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126). <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->

The `-dirty` suffix indicates modifications were made beyond the tagged release. The bootloader includes:
- RV1126 board support
- Device tree blob for hardware initialization
- Secure boot configuration (OP-TEE integration)

**Required Disclosure:**
- Complete U-Boot source tree
- Rockchip RV1126 board support code
- U-Boot device tree source
- Build configuration and instructions

### 3. BusyBox

| Property | Value |
|----------|-------|
| **Version** | 1.27.2 | <!-- cite: results/rootfs.toml#busybox_version -->
| **License** | GPL-2.0-only |
| **Build Date** | 2025-11-27 08:14:38 UTC |
| **Evidence** | Version string in binary |

**Source Code Status:** RELEASED & VERIFIED — BusyBox 1.27.2 source, Rockchip patches, and `board/rockchip/common/base/busybox.config` are published in [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018). Automated comparison (`scripts/analyze_buildroot_upstream.py`) confirms **0 semantic differences** between the shipped `/busybox.config` in v1.7.2 and `board/rockchip/common/base/busybox.config` (`busybox_config_exact_match = true`). <!-- cite: results/buildroot_upstream.toml#busybox_config_diff_count --> <!-- cite: results/buildroot_upstream.toml#busybox_config_exact_match -->

While upstream BusyBox source is available, the specific configuration used to build this binary determines which applets are included. The build configuration must be provided.

**Required Disclosure:**
- BusyBox source (or reference to upstream version)
- `.config` file showing enabled applets
- Any patches applied
- Build instructions

### 4. GNU Coreutils

| Property | Value |
|----------|-------|
| **License** | GPL-3.0+ |
| **Evidence** | Binary present at `/usr/bin/coreutils` | <!-- cite: results/rootfs.toml#gpl_binaries -->

**Source Code Status:** RELEASED & VERIFIED — GNU Coreutils 8.30 is enabled in `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` (via `debug.config`) and matches the shipped binary version in [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018). <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count -->

**Required Disclosure:**
- Source code or reference to upstream version
- Build configuration
- Any patches applied

### 5. bcmdhd WiFi Driver

| Property | Value |
|----------|-------|
| **License** | GPL-2.0 (with Broadcom exception) |
| **Location** | `/system/lib/modules/bcmdhd.ko` |
| **Evidence** | Kernel module in firmware |

**Source Code Status:** RELEASED — bcmdhd driver source (`drivers/net/wireless/rockchip_wlan/rkwifi/bcmdhd/`) and `arch/arm/configs/rv1126_gl_rm1_defconfig` are published in [gl-inet/kernel-4.19](https://github.com/gl-inet/kernel-4.19). <!-- cite: results/bsp_repos.toml#kernel_rm1_defconfig_found -->

This is a Broadcom wireless driver that must be distributed with source code when included in a GPL kernel.

**Required Disclosure:**
- Complete driver source code
- Build configuration

### 6. Modified uStreamer (GPL-3.0) & Additional GPL Tools

#### uStreamer v6.37 (Major Unpublished GPL-3.0 Derivative)

| Property | Value |
|----------|-------|
| **Version** | 6.37 | <!-- cite: results/buildroot_upstream.toml#ustreamer_shipped_version -->
| **License** | GPL-3.0 |
| **Artifacts** | `/usr/bin/ustreamer`, `/usr/bin/ustreamer-dump`, `/usr/lib/ustreamer/janus/libjanus_ustreamer.so`, `ustreamer.cpython-312-arm-linux-gnueabihf.so` | <!-- cite: results/buildroot_upstream.toml#ustreamer_shipped_artifacts -->
| **Evidence** | Custom RV1126 hardware encoders (`rv1126_h264_encoder`, `rv1126_h265_encoder`, `rv1126_mjpeg_encoder`; 305 RV1126/RKMPP strings) linked against `libeasymedia.so.1` & `libthird_media.so` | <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers --> <!-- cite: results/buildroot_upstream.toml#ustreamer_linked_rockchip_libs -->

**Source Code Status:** NOT PUBLICLY AVAILABLE — GL.iNet heavily modified PiKVM's GPL-3.0 `uStreamer` to add custom RV1126 hardware encoding support, built inside their internal Buildroot tree, but `package/ustreamer` is completely absent from [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018), [gl-inet/glkvm](https://github.com/gl-inet/glkvm), and all other public GL.iNet repositories. <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot -->

#### Additional GPL Utilities (Audited via `scripts/analyze_buildroot_upstream.py`)

Note: `gzip`, `tar`, `grep`, `sed`, and `awk` in v1.7.2 are **BusyBox symlinks** (`-> busybox`), covered by BusyBox's exact `.config` match above. Standalone copyleft tools with gaps in `gl-inet/buildroot-2018`:

| Tool | License | Shipped vs. `buildroot-2018` Status |
|------|---------|-------------------------------------|
| htop | GPL-2.0+ | **Version mismatch:** shipped `3.3.0` vs. `2.0.2` (not enabled in RM1 defconfig) <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> |
| wireguard-tools (`wg`) | GPL-2.0 | **Version mismatch:** shipped `1.0.20210223` vs. `0.0.20180218` (not enabled in RM1 defconfig) | <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count -->
| i2c-tools | GPL-2.0+ / LGPL-2.1+ | **Version mismatch:** shipped `4.3` vs. `4.2` (enabled in RM1 defconfig) |
| perf (`linux-tools`) | GPL-2.0 | **Explicitly disabled** in RM1 defconfig (`# BR2_PACKAGE_LINUX_TOOLS_PERF is not set`) despite shipping `/usr/bin/perf` |
| bash, valgrind, iptables, socat, wget, xz, fio, attr, cifs-utils, exfat-utils, iproute2, screen, gdb | GPL-2.0 / GPL-3.0 | Matching versions in `buildroot-2018`, but **not enabled** in `rockchip_rv1126_rv1109_gl_rm1_defconfig` <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count --> |
| vim | Charityware (GPL-compatible) | Present at `/usr/bin/vim` (8.0); not enabled in RM1 defconfig | <!-- cite: results/rootfs.toml#gpl_binaries -->

### 7. FFmpeg Libraries (LGPL/GPL)

| Library | Version | License |
|---------|---------|---------|
| libavcodec | 58.35.100 | LGPL-2.1+ (or GPL if built with GPL components) | <!-- cite: results/rootfs.toml#shared_libraries -->
| libavformat | 58.20.100 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| libavfilter | 7.40.101 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| libavdevice | 58.5.100 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| libavutil | 56.22.100 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->

**Source Code Status:** PARTIALLY RELEASED — Embedded configure flags extracted from `/usr/bin/ffmpeg` (`scripts/analyze_buildroot_upstream.py`) confirm FFmpeg 4.1.3 was built with `--disable-gpl --disable-nonfree --enable-version3 --enable-rkmpp --enable-librga`, making the shipped binaries **LGPL-3.0** (not GPL). <!-- cite: results/buildroot_upstream.toml#ffmpeg_gpl_enabled --> <!-- cite: results/buildroot_upstream.toml#ffmpeg_version3_enabled --> <!-- cite: results/buildroot_upstream.toml#ffmpeg_rkmpp_enabled --> FFmpeg 4.1.3 and 20 Rockchip patches are in [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018), but `BR2_PACKAGE_FFMPEG` is **not enabled** in `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig`. <!-- cite: results/buildroot_upstream.toml#ffmpeg_enabled_in_rm1_defconfig -->

FFmpeg's license depends on build configuration. If built with `--enable-gpl` or linked against GPL libraries (e.g., x264), the entire binary is GPL. Source must be provided either way.

**Required Disclosure:**
- Complete FFmpeg source tree
- Build configuration (configure flags)
- Any patches applied

### 8. LGPL-Licensed Libraries

The following libraries are under LGPL, requiring source code for the library (including modifications) and means to re-link:

| Library | Version | License |
|---------|---------|---------|
| glibc | 2.28 | LGPL-2.1+ |
| libstdc++ | 6.0.25 | GPL-3.0 with Runtime Exception | <!-- cite: results/rootfs.toml#shared_libraries -->
| GLib | 2.64.4 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| D-Bus | 3.19.4 | GPL-2.0+ or AFL-2.1 | <!-- cite: results/rootfs.toml#shared_libraries -->
| BlueZ (libbluetooth) | 3.18.16 | GPL-2.0+ |
| ALSA lib | 2.0.0 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| libdrm | 2.4.0 | MIT (permissive) | <!-- cite: results/rootfs.toml#license_files -->
| libcurl | 4.7.0 | MIT/X derivate | <!-- cite: results/rootfs.toml#shared_libraries -->
| OpenSSL | 1.1 | OpenSSL License / Apache 2.0 |
| GnuTLS | 30.14.9 | LGPL-2.1+ | <!-- cite: results/rootfs.toml#shared_libraries -->
| nettle | 6.4 | LGPL-3.0+ / GPL-2.0+ |
| libevent | 2.1 | BSD-3-Clause |
| Janus Gateway | 1.3.1 (soname 2.0.6) | GPL-3.0 | <!-- cite: results/rootfs.toml#shared_libraries --> <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count -->
| live555 | - | LGPL-3.0 |
| libmad | 0.2.1 | GPL-2.0 | <!-- cite: results/rootfs.toml#shared_libraries -->

**Note:** BlueZ, D-Bus, libmad, and Janus Gateway are GPL-licensed, requiring full source disclosure.

**Source Code Status:** MIXED — BlueZ 5.50, ALSA lib/utils, D-Bus, GLib 2.64.4, libmad, and libv4l match versions and are enabled (directly or via dependency selection) in [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018)'s RM1 defconfig. <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count --> However, **Janus Gateway** is confirmed via ELF32 `janus_version_string` to be **1.3.1** (GPL-3.0), whereas `buildroot-2018` only ships `v0.2.6` and does not enable it (`copyleft_version_mismatch_count = 4`); `gnutls`, `nettle`, `live555`, `ubus`, `libuci`, and `libgpiod` exist at matching versions in `buildroot-2018` but are not enabled in the RM1 defconfig. <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count --> The shipped glibc 2.28 comes from the prebuilt `gcc-arm-8.3-2019.03-x86_64-arm-linux-gnueabihf` external toolchain bundled in [gl-inet/glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126), though toolchain source/LGPL re-linking documentation is not explicitly included. <!-- cite: results/bsp_repos.toml#sdk_toolchains -->

**Required Disclosure:**
- Source code for all LGPL/GPL libraries
- Build configurations
- Means to re-link (object files or source for proprietary portions)

---

## Build System Analysis

| Property | Value |
|----------|-------|
| **Build System** | Buildroot 2018.02-rc3 |
| **Buildroot Commit** | gd56bbacb |
| **SDK Base** | Rockchip RV1126/RV1109 Linux SDK |

The firmware is built using Buildroot, which is itself GPL-licensed. GL.iNet has updated [gl-inet/buildroot-2018](https://github.com/gl-inet/buildroot-2018) (originally squashed from BSP commit `a439fb32`) to include `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` and the `board/rockchip/` overlay directory, and published [gl-inet/glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) with `build.sh`, `update_sources.sh`, and both cross-toolchains (`gcc-linaro-6.3.1-2017.05` for kernel and `gcc-arm-8.3-2019.03` for Buildroot). <!-- cite: results/bsp_repos.toml#buildroot_bsp_reference_commit --> <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> <!-- cite: results/bsp_repos.toml#buildroot_board_overlay_present --> <!-- cite: results/bsp_repos.toml#sdk_toolchains -->

Remaining build-system gaps verified by `scripts/analyze_buildroot_upstream.py`:
- `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` adds **0** enabled packages over Rockchip's generic `rockchip_rv1126_rv1109_defconfig` and appends **39** `# BR2_PACKAGE_* is not set` lines (even disabling `BR2_PACKAGE_LINUX_TOOLS_PERF` despite shipping `/usr/bin/perf`) <!-- cite: results/buildroot_upstream.toml#rm1_defconfig_added_enabled_count --> <!-- cite: results/buildroot_upstream.toml#rm1_defconfig_disabled_count -->
- Across 42 audited copyleft packages in shipped v1.7.2: **16** match & are enabled, **21** exist at matching versions in `buildroot-2018` but are not enabled in the RM1 defconfig, **4** have version mismatches (`janus 1.3.1`, `htop 3.3.0`, `wg 1.0.20210223`, `i2c-tools 4.3`), and **1** (`ustreamer 6.37`, custom-modified for RV1126) is completely absent from `buildroot-2018` <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited --> <!-- cite: results/buildroot_upstream.toml#copyleft_missing_from_buildroot_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count -->
- Missing U-Boot integration (`sdk_uboot_present = false`; U-Boot is absent from `glkvm-opensdk-rv1126`) <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->

See [buildroot-2018#1](https://github.com/gl-inet/buildroot-2018/issues/1).

---

## What Has Been Released

GL.iNet has released the following on GitHub:

### KVMD Application (gl-inet/glkvm)
- **License:** GPL-3.0
- **Contents:** Application-layer daemon (Python, JavaScript, C)
- **URL:** https://github.com/gl-inet/glkvm

This repository contains the userspace KVMD application, a derivative of the PiKVM project.

### OpenSDK Wrapper (gl-inet/glkvm-opensdk-rv1126) — June 2026
- **Contents:** SDK build scripts (`build.sh`, `update_sources.sh`) and bundled cross-toolchains (`gcc-linaro-6.3.1-2017.05-x86_64_arm-linux-gnueabihf` and `gcc-arm-8.3-2019.03-x86_64-arm-linux-gnueabihf`) <!-- cite: results/bsp_repos.toml#sdk_repo_url --> <!-- cite: results/bsp_repos.toml#sdk_has_build_script --> <!-- cite: results/bsp_repos.toml#sdk_toolchains -->
- **URL:** https://github.com/gl-inet/glkvm-opensdk-rv1126
- **Commit:** `048e45c4e9` (`Initial commit`, 12,706 files) <!-- cite: results/bsp_repos.toml#sdk_head_commit --> <!-- cite: results/bsp_repos.toml#sdk_total_files -->
- **Gap:** Does **not** include or fetch U-Boot (`sdk_uboot_present = false`) <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->

### Kernel Source (gl-inet/kernel-4.19) — Updated 2026
- **Contents:** Rockchip RV1126 BSP kernel tree (4.19.111) plus RM1 DTS and defconfig (72,717 files) <!-- cite: results/bsp_repos.toml#kernel_repo_url --> <!-- cite: results/bsp_repos.toml#kernel_total_files -->
- **URL:** https://github.com/gl-inet/kernel-4.19
- **Commit:** `205a688f5b` (force-pushed single `"first commit"`, replacing Jan 2026 commit `fc316e95`) <!-- cite: results/bsp_repos.toml#kernel_head_commit -->
- **BSP reference:** Base tree from Rockchip BSP commit `cc9228323509bf2bd59ed73ade9dd3276c97549c` ([initial Jan 2026 diff](https://gist.github.com/samueldr/b68142df0b7843263294e913fee4f037)) <!-- cite: results/bsp_repos.toml#kernel_bsp_reference_commit -->
- **Added for RM1:**
  - `arch/arm/boot/dts/rv1126-gl-rm1.dts` (plus test `.dtsi` files) <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_files -->
  - `arch/arm/configs/rv1126_gl_rm1_defconfig` <!-- cite: results/bsp_repos.toml#kernel_rm1_defconfig_files -->
- **Still missing for RM1 compliance (`results/kernel_upstream.toml`):**
  - C source code for 2 compiled-in drivers present in shipped `vmlinux`: `lt6911c`/`lt6911uxc` (Lontium HDMI-to-MIPI-CSI bridge) and `gl_hw_info` (GL.iNet factory-data platform driver) <!-- cite: results/kernel_upstream.toml#missing_driver_count -->
  - 15 semantic property differences between compiled `rv1126-gl-rm1.dts` and shipped v1.7.2 DTB (including `rkcif_mipi_lvds`, `rkcif_dvp`, `watchdog@ff680000`, `iommu@ffb51a00`, `reserved-memory/isp`, and `dwmmc@ffc50000`) <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->
- **Open issue:** [kernel-4.19#1](https://github.com/gl-inet/kernel-4.19/issues/1) — Missing GL.iNet changes <!-- cite: results/bsp_repos.toml#kernel_issue_url -->

### Buildroot (gl-inet/buildroot-2018) — Updated 2026
- **Contents:** Rockchip BSP Buildroot (2018.02-rc3) plus RM1 defconfig and `board/rockchip/` overlay directory (17,173 files) <!-- cite: results/bsp_repos.toml#buildroot_repo_url --> <!-- cite: results/bsp_repos.toml#buildroot_total_files -->
- **URL:** https://github.com/gl-inet/buildroot-2018
- **Commit:** `931056d024` (force-pushed single `"first commit"`, replacing Jan 2026 commit `4a4f065a`) <!-- cite: results/bsp_repos.toml#buildroot_head_commit -->
- **BSP reference:** Base tree from Rockchip BSP commit `a439fb32a06a78a2283aa03e32cabb6e531e73bd` <!-- cite: results/bsp_repos.toml#buildroot_bsp_reference_commit -->
- **Added for RM1:**
  - `configs/rockchip_rv1126_rv1109_gl_rm1_defconfig` <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_files -->
  - `board/rockchip/` overlay directory (`buildroot_board_overlay_present = true`) <!-- cite: results/bsp_repos.toml#buildroot_board_overlay_present -->
- **Script-verified gaps (`results/buildroot_upstream.toml`):**
  - `rockchip_rv1126_rv1109_gl_rm1_defconfig` adds `0` packages over `rockchip_rv1126_rv1109_defconfig` and disables `39` packages <!-- cite: results/buildroot_upstream.toml#rm1_defconfig_added_enabled_count --> <!-- cite: results/buildroot_upstream.toml#rm1_defconfig_disabled_count -->
  - BusyBox `.config` is an **exact match** (`0` diffs), and 16/42 audited copyleft packages match & are enabled <!-- cite: results/buildroot_upstream.toml#busybox_config_exact_match --> <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count -->
  - Modified GPL-3.0 `uStreamer 6.37` is absent; 4 copyleft packages lag behind shipped versions (`janus 1.3.1`, `htop 3.3.0`, `wg 1.0.20210223`, `i2c-tools 4.3`); 21 copyleft packages are not enabled in the RM1 defconfig <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count -->
- **Open issue:** [buildroot-2018#1](https://github.com/gl-inet/buildroot-2018/issues/1) — Missing GL-RM1 build configuration <!-- cite: results/bsp_repos.toml#buildroot_issue_url -->

### Still Not Released
- **Modified `uStreamer` v6.37 (GPL-3.0)** — Heavily patched by GL.iNet with custom RV1126 hardware encoders (`rv1126_h264_encoder`, `rv1126_h265_encoder`, `rv1126_mjpeg_encoder`), completely absent from `gl-inet/buildroot-2018`, `gl-inet/glkvm`, and all public GL.iNet repos. <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers -->
- **U-Boot 2017.09 (`2017.09-gfd8bfa2acd-dirty`)** — No source repository published and omitted from `glkvm-opensdk-rv1126`. GL.iNet has U-Boot repos for other platforms (IPQ, MTK, QCA) but not RV1126/RM1. <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->
- **Compiled-in kernel drivers (`lt6911c` / `lt6911uxc` and `gl_hw_info`)** — Verified present in shipped `vmlinux` (`output/kernel/boot-kernel.bin`), zero C source matches in `gl-inet/kernel-4.19`. <!-- cite: results/kernel_upstream.toml#missing_driver_count -->
- **Shipped v1.7.2 DTB delta** — 15 semantic property differences remain between `arch/arm/boot/dts/rv1126-gl-rm1.dts` and the shipped DTB. <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->
- **Real RM1 Buildroot defconfig & upgraded copyleft package recipes** — `janus-gateway 1.3.1`, `htop 3.3.0`, `wireguard-tools 1.0.20210223`, `i2c-tools 4.3`, plus RM1 defconfig enabling the 21 additional shipped copyleft packages (`ffmpeg`, `bash`, `perf`, `valgrind`, `iptables`, etc.). <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count -->
- **External toolchain (glibc 2.28) source & LGPL re-linking info** — `gcc-arm-8.3-2019.03` binary toolchain is bundled in `glkvm-opensdk-rv1126`, explaining glibc 2.28, but corresponding toolchain source/offer and LGPL re-linking guidance are not documented. <!-- cite: results/bsp_repos.toml#sdk_toolchains -->

---

## What Still Must Be Released

To achieve complete GPL/LGPL compliance for firmware v1.7.2, GL.iNet still needs to provide the following **remaining** items (excluding components already published in `kernel-4.19`, `buildroot-2018`, `glkvm-opensdk-rv1126`, and `glkvm`):

### Critical Priority (GPL-2.0 / GPL-3.0 - Confirmed Missing)

1. **Modified `uStreamer` v6.37 (GPL-3.0)** <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers -->
   - Complete modified C source code including GL.iNet's custom `rv1126_h264_encoder`, `rv1126_h265_encoder`, and `rv1126_mjpeg_encoder` backends, Python extension, and `libjanus_ustreamer.so` plugin build recipes

2. **U-Boot 2017.09 (`2017.09-gfd8bfa2acd-dirty`)** <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->
   - Complete U-Boot source tree (including dirty/local modifications)
   - RV1126 / GL-RM1 board configuration and device tree source
   - Build instructions / integration in `glkvm-opensdk-rv1126`

3. **Missing Linux Kernel 4.19.111 Drivers & DTS Delta** <!-- cite: results/rootfs.toml#kernel_version --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->
   - C source code and Kconfig/Makefile entries for compiled-in `lt6911c` / `lt6911uxc` (Lontium HDMI-to-MIPI-CSI bridge driver)
   - C source code and Kconfig/Makefile entries for compiled-in `gl_hw_info` (GL.iNet factory-data platform driver)
   - Device tree source matching the shipped v1.7.2 DTB (resolving the 15 semantic property differences in `rv1126-gl-rm1.dts`)

### Medium Priority (Buildroot Recipes & LGPL)

4. **Buildroot RM1 Defconfig & Upgraded Copyleft Recipes** <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count -->
   - Updated package recipes/sources for `janus-gateway 1.3.1` (GPL-3.0), `htop 3.3.0` (GPL-2.0+), `wireguard-tools 1.0.20210223` (GPL-2.0), and `i2c-tools 4.3` (GPL-2.0+ / LGPL-2.1+) <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count -->
   - Actual RM1 Buildroot defconfig enabling the 21 shipped copyleft packages (`ffmpeg` LGPL-3.0, `bash`, `perf`, `valgrind`, `iptables`, `socat`, `wget`, `xz`, `fio`, `attr`, `ubus`, `libuci`, `libgpiod`, `cifs-utils`, `exfat-utils`, `iproute2`, `screen`, `gdb`, `nettle`, `gnutls`, `live555`)

5. **External Toolchain (glibc 2.28) & LGPL Re-linking** <!-- cite: results/bsp_repos.toml#sdk_toolchains -->
   - Corresponding source / written offer for the bundled `gcc-arm-8.3-2019.03` toolchain's glibc 2.28
   - Object files or instructions sufficient to re-link any proprietary binaries dynamically or statically linked against LGPL libraries

### Not Legally Required Under GPL/LGPL
- **Permissive/non-copyleft userspace upgrades:** `python3 3.12.5` (PSF), `nginx 1.26.2` (BSD-2-Clause), `openldap 2.5.18`, `rtty` (MIT), `ttyd` (MIT), `tailscale` (BSD-3-Clause), `zerotier-one` (BSL-1.1), `cloudflared` (Apache-2.0) <!-- cite: results/buildroot_upstream.toml#copyleft_packages -->
- **Proprietary userspace applications** (`kvmd-bin-master`: `led_event_controller`, `lt6911c_upgrade`, `watchdogd`, `check_image_validity`; `gl-cloud`, `gl-p2p-daemon`, `fgb_auto`) that only communicate with the kernel over standard Linux interfaces and are not derivative works of GPL code
- **Vendor binary firmware blobs** (e.g., Rockchip DDR/miniloader/OP-TEE binaries, WiFi firmware, `librkaiq.so`) not covered by copyleft licenses
- **Hardware schematics or non-GPL factory tools** (useful for independent reverse engineering, not GPL obligations)

### Independent Reconstruction Track ("Don't Wait on Upstream")
For legally required GPL components that remain unpublished, the project is also evaluating direct black-box reconstruction from shipped firmware binaries so open-source RM1 support is not blocked on upstream timelines:
1. **`rv1126-gl-rm1.dts` parity patch** — 15 semantic property diffs already isolated in `results/kernel_upstream.toml`.
2. **`gl_hw_info` platform driver** — Small compiled-in driver in decompressed `vmlinux` reading `/dev/mmcblk0p9` (`factory_data`) + `gl_hw` DTS node. <!-- cite: results/kernel_drivers.toml#gl_hw_info_functions -->
3. **`lt6911c` / `lt6911uxc` HDMI bridge driver** — Compiled into `vmlinux`; I2C register tables and `lt6911c_parse_of` logic extractable via Ghidra.
4. **`uStreamer` RV1126 hardware encoder glue** — Diffing shipped `/usr/bin/ustreamer` against open-source `pikvm/ustreamer` v6.37 isolates the `rv1126_{h264,h265,mjpeg}_encoder` wrapper over `libeasymedia.so.1`. <!-- cite: results/ustreamer_rv1126.toml#binary_path -->

---

## Source Code Request Template

The following may be used as a targeted GPL source code request covering only the verified remaining gaps:

---

**To:** GL.iNet Support / Legal Department
**Subject:** Follow-Up GPL Source Code Request - GL-RM1 Comet Firmware v1.7.2 <!-- cite: results/binwalk.toml#firmware_file -->

Dear GL.iNet,

Thank you for publishing `gl-inet/glkvm-opensdk-rv1126` and adding the GL-RM1 configurations to `gl-inet/kernel-4.19` and `gl-inet/buildroot-2018`. Pursuant to the GNU General Public License versions 2 and 3, I am requesting the remaining complete corresponding source code for the GPL-licensed software distributed in the GL.iNet Comet (GL-RM1) device, firmware version 1.7.2: <!-- cite: results/binwalk.toml#firmware_file -->

1. **Modified `uStreamer` v6.37 (GPL-3.0)**, which is absent from `gl-inet/buildroot-2018` and `gl-inet/glkvm`:
   - Complete modified C source code including the custom RV1126 hardware encoders (`rv1126_h264_encoder`, `rv1126_h265_encoder`, `rv1126_mjpeg_encoder`), Python bindings, and `libjanus_ustreamer.so` plugin

2. **U-Boot `2017.09-gfd8bfa2acd-dirty` (GPL-2.0+)**, which is not yet published and is absent from `glkvm-opensdk-rv1126`:
   - Complete U-Boot source tree including all local modifications
   - GL-RM1 / RV1126 board support, defconfig, device tree sources, and build instructions

3. **Missing compiled-in Linux kernel 4.19.111 (GPL-2.0) drivers and DTS sources** absent from `gl-inet/kernel-4.19` (`205a688f5b`): <!-- cite: results/rootfs.toml#kernel_version -->
   - Complete C source code and Kbuild files for the compiled-in `lt6911c` / `lt6911uxc` HDMI-to-MIPI-CSI bridge driver
   - Complete C source code and Kbuild files for the compiled-in `gl_hw_info` platform driver
   - The exact device tree sources (`.dts`/`.dtsi`) corresponding to the DTB shipped in firmware v1.7.2 (resolving differences in `rkcif_mipi_lvds`, `rkcif_dvp`, `watchdog@ff680000`, `iommu@ffb51a00`, `reserved-memory/isp`, and `dwmmc@ffc50000`)

4. **Updated Buildroot recipes and RM1 defconfig** in `gl-inet/buildroot-2018` (`931056d024`):
   - Package recipes/sources for upgraded copyleft packages shipped in v1.7.2 (`janus-gateway 1.3.1`, `htop 3.3.0`, `wireguard-tools 1.0.20210223`, `i2c-tools 4.3`) and the actual RM1 defconfig enabling the 21 additional shipped copyleft packages (e.g., `ffmpeg`, `bash`, `perf`, `valgrind`, `iptables`) <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count -->

5. **Corresponding source code / offer for glibc 2.28** distributed via the bundled `gcc-arm-8.3-2019.03` toolchain in `glkvm-opensdk-rv1126`.

As a recipient of GPL-licensed binaries, I am entitled to receive this complete corresponding source code under the terms of the GPL. Please provide instructions for obtaining these sources.

Sincerely,
[Your Name]

---

## Responsible Parties

Under GPL, **each entity in the distribution chain that commercially distributes GPL software has its own independent obligation to comply**. A manufacturer cannot simply rely on their upstream vendor's source code offer - they must provide their own compliant offer when distributing to customers.

### GL.iNet (Shenzhen GL Technologies Co., Ltd.)

| Attribute | Value |
|-----------|-------|
| **Role** | Device manufacturer and firmware distributor to end users |
| **Legal Obligation** | **Must provide GPL source code to any customer who receives the device** |
| **Cannot Delegate** | GL.iNet cannot simply point customers to Rockchip; they must provide source themselves |
| **Website** | https://www.gl-inet.com |
| **Support** | https://www.gl-inet.com/support/ |

**GL.iNet is the primary party responsible for GPL compliance** because they are the entity distributing GPL-licensed binaries to end users (customers). Even if Rockchip provided pre-compiled binaries, GL.iNet has an independent obligation to provide source code.

### Rockchip Electronics Co., Ltd.

| Attribute | Value |
|-----------|-------|
| **Role** | SoC vendor, SDK provider to manufacturers |
| **Obligation to GL.iNet** | Should provide SDK source code to GL.iNet |
| **Obligation to End Users** | Generally none, unless Rockchip directly distributes to end users |
| **SDK** | Rockchip RV1126/RV1109 Linux SDK |

Rockchip's primary obligation is to provide source code to their direct customers (GL.iNet and other manufacturers). However, if Rockchip's license agreements prevent GL.iNet from redistributing the source, this does not excuse GL.iNet from GPL compliance - it means GL.iNet should not have distributed the binaries.

### Legal Basis

From the [Software Freedom Law Center's GPL Compliance Guide](https://softwarefreedom.org/resources/2008/compliance-guide.html):

> "The license terms apply to anyone who distributes GPL'd software, regardless of whether they are the original distributor... Commercial redistributors cannot avail themselves of the option (c) exception, and so while your offer for source must be good to anyone who receives the offer (under v2) or the object code (under v3), it cannot extinguish the obligations of anyone who commercially redistributes your product."

---

## Evidence Documentation

This analysis is based on technical examination of:

1. **Firmware image:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/binwalk.toml#firmware_file -->
   - Source: https://fw.gl-inet.com/kvm/rm1/release/
   - SHA256: `d232a20d7d22fd19f8d9bfa00a9cdda199bc622d016839a51745f84bf0975db6` <!-- cite: results/binwalk.toml#firmware_sha256 -->

2. **Extraction tools:** binwalk, unsquashfs, dtc

3. **Analysis repository:** https://github.com/stvhay/glinet-comet-reverse-gpl

Supporting evidence files:
- [Kernel Version Analysis](analysis/kernel-version.md)
- [U-Boot Version Analysis](analysis/uboot-version.md)
- [GPL Binaries List](analysis/gpl-binaries.md)
- [Device Tree Analysis](analysis/device-trees.md)
- [Build Information](analysis/build-info.md)

---

## References

- [GNU General Public License v2](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html)
- [GNU General Public License v3](https://www.gnu.org/licenses/gpl-3.0.html)
- [BusyBox License](https://busybox.net/license.html)
- [GL.iNet Forum Discussion on Open Source](https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955)
- [GL.iNet GLKVM GitHub Repository](https://github.com/gl-inet/glkvm)
- [Rockchip Open Source Documentation](https://opensource.rock-chips.com/)
- [Rockchip U-Boot Repository](https://github.com/rockchip-linux/u-boot)
- [GL.iNet Kernel 4.19 Repository](https://github.com/gl-inet/kernel-4.19)
- [GL.iNet Buildroot 2018 Repository](https://github.com/gl-inet/buildroot-2018)
- [GL.iNet OpenSDK RV1126 Repository](https://github.com/gl-inet/glkvm-opensdk-rv1126)

---

## Revision History

| Version | Date | Changes |
|---------|------|---------|
| 0.3 | December 2025 | Initial analysis; added LGPL components, FFmpeg, clarified responsible parties |
| 0.4 | March 2026 | Updated for GL.iNet's January 2026 BSP repo publications; documented remaining compliance gaps |
| 0.5 | December 2026 | Updated for GL.iNet's `glkvm-opensdk-rv1126` SDK and RM1 DTS/defconfig/overlay updates; added script-verified kernel driver (`lt6911c`, `gl_hw_info`) and 15-property DTB diff audit (`results/kernel_upstream.toml`); narrowed source request to verified remaining GPL gaps |
| 0.6 | December 2026 | Added 42-package Buildroot-vs-rootfs copyleft parity audit (`results/buildroot_upstream.toml`): verified BusyBox `.config` exact match, identified unpublished modified GPL-3.0 `uStreamer 6.37` (RV1126 encoders), corrected Janus to `1.3.1`, verified FFmpeg is LGPL-3.0 (`--disable-gpl --enable-version3`), and documented DIY reconstruction track | <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited -->
