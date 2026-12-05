# GL.iNet Comet GPL Compliance Analysis

[![CI](https://github.com/stvhay/glinet-comet-reverse-gpl/actions/workflows/ci.yml/badge.svg)](https://github.com/stvhay/glinet-comet-reverse-gpl/actions/workflows/ci.yml)
[![Live Status](https://img.shields.io/badge/status-live%20updates-blue)](https://gist.github.com/stvhay/165f51b518db358f3515610af94e01fb)

---

> **STATUS UPDATE** — December 2026
>
> GL.iNet has made substantial progress since their initial January 2026 BSP dump: they updated [kernel-4.19](https://github.com/gl-inet/kernel-4.19) with an RM1 DTS and defconfig, updated [buildroot-2018](https://github.com/gl-inet/buildroot-2018) with an RM1 defconfig and `board/rockchip/` overlays, and published [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) with build scripts and bundled cross-toolchains. <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> <!-- cite: results/bsp_repos.toml#sdk_has_build_script -->
>
> **Remaining script-verified GPL/LGPL gaps:**
> - **Modified `uStreamer` v6.37 (GPL-3.0)** — Heavily modified with custom RV1126 hardware encoders (`rv1126_h264_encoder`, `rv1126_h265_encoder`, `rv1126_mjpeg_encoder`), completely absent from `gl-inet/buildroot-2018` and all public GL.iNet repos. <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers -->
> - **U-Boot 2017.09 (GPL-2.0+)** — Completely unpublished and absent from `glkvm-opensdk-rv1126`. <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->
> - **Linux Kernel 4.19.111 (GPL-2.0)** — Missing C source for 2 compiled-in drivers (`lt6911c`, `gl_hw_info`), and `rv1126-gl-rm1.dts` has 15 semantic property differences from shipped v1.7.2 DTB. <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->
> - **Buildroot RM1 defconfig & version gaps** — Across 42 audited copyleft packages, `rockchip_rv1126_rv1109_gl_rm1_defconfig` adds 0 packages over Rockchip's generic defconfig and disables 39; 4 shipped copyleft packages have newer versions than `buildroot-2018` (`janus 1.3.1`, `htop 3.3.0`, `wg 1.0.20210223`, `i2c-tools 4.3`) and 21 are not enabled in the RM1 defconfig. <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited --> <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_not_enabled_in_defconfig_count -->
>
> See open issues on [kernel-4.19](https://github.com/gl-inet/kernel-4.19/issues/1) and [buildroot-2018](https://github.com/gl-inet/buildroot-2018/issues/1).

---

**GL.iNet ships GPL-licensed software in their Comet (GL-RM1) KVM device. While GL.iNet has published kernel, Buildroot, and OpenSDK repositories with RM1 configurations, complete corresponding source code is still missing for modified GPL-3.0 `uStreamer` v6.37, U-Boot 2017.09, two compiled-in kernel drivers (`lt6911c`, `gl_hw_info`), and several upgraded Buildroot packages.** <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> <!-- cite: results/kernel_upstream.toml#missing_driver_count -->

This project analyzes the firmware to separate legally required GPL/LGPL obligations from optional items and verify what source code GL.iNet has—and has not—released.

## Key Findings

Automated audits across 42 shipped copyleft packages, the decompressed Linux kernel, and U-Boot show substantial GL.iNet progress alongside specific script-verified GPL/LGPL gaps: <!-- cite: results/buildroot_upstream.toml#copyleft_packages_audited -->

| Component | License | Source Released? | Notes |
|-----------|---------|:---:|---|
| uStreamer 6.37 | GPL-3.0 | :x: No | Custom RV1126 H.264/H.265/MJPEG encoders (`libeasymedia`); absent from all GL.iNet repos <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers --> |
| U-Boot 2017.09 | GPL-2.0+ | :x: No | Not published; omitted from [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> |
| Linux Kernel 4.19.111 | GPL-2.0 | :warning: Partial | [RM1 DTS & defconfig published](https://github.com/gl-inet/kernel-4.19), but 2 compiled-in drivers (`lt6911c`, `gl_hw_info`) missing from C source and 15 semantic DTS diffs vs. shipped 1.7.2 <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> |
| Janus Gateway 1.3.1 | GPL-3.0 | :warning: Partial | Shipped `1.3.1` vs. `0.2.6` in [buildroot-2018](https://github.com/gl-inet/buildroot-2018) (not enabled in RM1 defconfig) <!-- cite: results/buildroot_upstream.toml#copyleft_version_mismatch_count --> |
| Buildroot 2018.02-rc3 | GPL-2.0+ | :warning: Partial | RM1 defconfig adds 0 packages over base Rockchip config; 16/42 copyleft pkgs match & enabled, 21 not enabled, 4 version mismatches (`janus`, `htop`, `wg`, `i2c-tools`), 1 missing (`ustreamer`) <!-- cite: results/buildroot_upstream.toml#rm1_defconfig_added_enabled_count --> <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count --> |
| FFmpeg 4.1.3 | LGPL-3.0 | :warning: Partial | Verified `--disable-gpl --enable-version3 --enable-rkmpp --enable-librga`; recipe in [buildroot-2018](https://github.com/gl-inet/buildroot-2018) but not enabled in RM1 defconfig <!-- cite: results/buildroot_upstream.toml#ffmpeg_gpl_enabled --> <!-- cite: results/buildroot_upstream.toml#ffmpeg_enabled_in_rm1_defconfig --> |
| glibc 2.28 | LGPL-2.1+ | :warning: Partial | External toolchain (`gcc-arm-8.3-2019.03`) bundled in [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126); toolchain source/re-linking details not documented <!-- cite: results/bsp_repos.toml#sdk_toolchains --> |
| BusyBox 1.27.2 | GPL-2.0 | :white_check_mark: Yes | Exact `.config` match (`0` diffs vs. `board/rockchip/common/base/busybox.config`) <!-- cite: results/buildroot_upstream.toml#busybox_config_exact_match --> |
| GNU Coreutils 8.30 | GPL-3.0+ | :white_check_mark: Yes | Enabled & version-matched in [buildroot-2018](https://github.com/gl-inet/buildroot-2018) <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count --> |
| BlueZ 5.50 | GPL-2.0+ | :white_check_mark: Yes | Enabled & version-matched in [buildroot-2018](https://github.com/gl-inet/buildroot-2018) <!-- cite: results/buildroot_upstream.toml#copyleft_enabled_match_count --> |
| bcmdhd WiFi Driver | GPL-2.0 | :white_check_mark: Yes | Source and `rv1126_gl_rm1_defconfig` published in [kernel-4.19](https://github.com/gl-inet/kernel-4.19) <!-- cite: results/bsp_repos.toml#kernel_rm1_defconfig_found --> |
| KVMD Application | GPL-3.0 | :white_check_mark: [Yes](https://github.com/gl-inet/glkvm) | |

Users have [requested source code on the GL.iNet forum](https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955). GL.iNet has since published RM1 board configs and the `glkvm-opensdk-rv1126` SDK wrapper, closing BusyBox, Coreutils, BlueZ, and bcmdhd compliance, while modified GPL-3.0 `uStreamer`, U-Boot 2017.09, missing compiled-in kernel drivers (`lt6911c`, `gl_hw_info`), and Buildroot package/version gaps remain open.

## Who Must Provide Source Code?

GL.iNet must provide source code to any customer who requests it. This is their legal obligation under the GPL. They cannot point customers to Rockchip or other suppliers—each distributor has an independent obligation.

**[Read the full compliance analysis →](docs/GPL-COMPLIANCE-ANALYSIS.md)**

## Run Your Own Analysis

```bash
nix develop
./scripts/analyze.sh
```

Results go to `output/`. See the **[Wiki](https://github.com/stvhay/glinet-comet-reverse-gpl/wiki)** for detailed usage and analysis reports.

## Contributing

Contributions are welcome! See **[CONTRIBUTING.md](CONTRIBUTING.md)** for:
- Quick start guide (nix develop, running tests)
- Black box methodology principles
- Issue templates and contribution workflow
- Code quality standards
- Path to maintainership

## Quality Management

This project follows an **ISO 9001:2015-aligned quality management system** adapted for AI-assisted open source development. Every finding in this analysis is traceable to automated scripts with documented methodology—ensuring reproducibility and credibility.

**Key QMS Features:**
- **100% Reproducibility** - All analysis results derive from committed scripts
- **≥60% Test Coverage** - 900+ automated tests validate analysis correctness
- **Dual-Trigger Reviews** - Quality reviews triggered by calendar date OR AI work-hours
- **Evidence-Based Documentation** - Jinja templates auto-cite source scripts for every claim

This rigor is essential for GPL compliance analysis where accuracy directly impacts legal obligations. See **[docs/quality/](docs/quality/)** for complete QMS documentation including quality policy, procedures, and risk management.

## Legal

This repository contains only scripts and documentation. No proprietary code or binaries are included.

## License

**AGPL-3.0 with Military Use Restrictions**

This project is licensed under the GNU Affero General Public License v3.0 with additional restrictions prohibiting military, weapons, and paramilitary use.

- [LICENSE.md](LICENSE.md) - Full AGPL-3.0 text
- [LICENSE.ADDENDUM.md](LICENSE.ADDENDUM.md) - Additional restrictions
- [RELICENSING.md](RELICENSING.md) - Relicensing notice (from GPL-2.0)

**Non-OSI Compliant:** The additional restrictions make this license non-compliant with the Open Source Definition. This is intentional.
