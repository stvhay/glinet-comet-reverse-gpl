# GL.iNet Comet GPL Compliance Analysis

[![CI](https://github.com/stvhay/glinet-comet-reverse-gpl/actions/workflows/ci.yml/badge.svg)](https://github.com/stvhay/glinet-comet-reverse-gpl/actions/workflows/ci.yml)
[![Live Status](https://img.shields.io/badge/status-live%20updates-blue)](https://gist.github.com/stvhay/165f51b518db358f3515610af94e01fb)

---

> **STATUS UPDATE** — December 2026
>
> GL.iNet has made substantial progress since their initial January 2026 BSP dump: they updated [kernel-4.19](https://github.com/gl-inet/kernel-4.19) with an RM1 DTS and defconfig, updated [buildroot-2018](https://github.com/gl-inet/buildroot-2018) with an RM1 defconfig and `board/rockchip/` overlays, and published [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) with build scripts and bundled cross-toolchains. <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> <!-- cite: results/bsp_repos.toml#sdk_has_build_script -->
>
> **Remaining script-verified GPL gaps:**
> - **U-Boot 2017.09** source remains completely unpublished and is absent from `glkvm-opensdk-rv1126`. <!-- cite: results/bsp_repos.toml#sdk_uboot_present -->
> - **Linux Kernel 4.19.111** is missing C source for 2 compiled-in drivers (`lt6911c` HDMI-to-MIPI bridge and `gl_hw_info` factory-data platform driver), and `rv1126-gl-rm1.dts` has 15 semantic property differences from the shipped 1.7.2 DTB. <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->
> - **Userspace parity:** Buildroot/userspace GPL package parity against the shipped 1.7.2 rootfs is under ongoing scripted audit.
>
> See open issues on [kernel-4.19](https://github.com/gl-inet/kernel-4.19/issues/1) and [buildroot-2018](https://github.com/gl-inet/buildroot-2018/issues/1).

---

**GL.iNet ships GPL-licensed software in their Comet (GL-RM1) KVM device. While GL.iNet has published kernel, Buildroot, and OpenSDK repositories with RM1 configurations, complete corresponding source code is still missing for U-Boot 2017.09 and two compiled-in kernel drivers (`lt6911c`, `gl_hw_info`), and the published RM1 DTS diverges from shipped firmware v1.7.2.** <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->

This project analyzes the firmware to separate legally required GPL/LGPL obligations from optional items and verify what source code GL.iNet has—and has not—released.

## Key Findings

The Comet (GL-RM1) contains at least 10 copyleft-licensed components. GL.iNet has released KVMD, base BSP trees, RM1 board configs, and an OpenSDK wrapper, leaving specific script-verified gaps below:

| Component | License | Source Released? | Notes |
|-----------|---------|:---:|---|
| Linux Kernel 4.19.111 | GPL-2.0 | :warning: Partial | [RM1 DTS & defconfig published](https://github.com/gl-inet/kernel-4.19), but 2 compiled-in drivers (`lt6911c`, `gl_hw_info`) missing from C source and 15 semantic DTS diffs vs. shipped 1.7.2 <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found --> <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> |
| U-Boot 2017.09 | GPL-2.0+ | :x: No | Not published; omitted from [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126) <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> |
| BusyBox 1.27.2 | GPL-2.0 | :warning: Partial | Source & RM1 Buildroot defconfig in [buildroot-2018](https://github.com/gl-inet/buildroot-2018); config parity vs. shipped binary pending <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> |
| GNU Coreutils | GPL-3.0+ | :warning: Partial | Package & RM1 defconfig in [buildroot-2018](https://github.com/gl-inet/buildroot-2018); shipped rootfs parity audit pending |
| bcmdhd WiFi Driver | GPL-2.0 | :white_check_mark: Yes | Source and `rv1126_gl_rm1_defconfig` published in [kernel-4.19](https://github.com/gl-inet/kernel-4.19) <!-- cite: results/bsp_repos.toml#kernel_rm1_defconfig_found --> |
| FFmpeg 58.x | LGPL-2.1+ | :warning: Partial | Package & RM1 defconfig in [buildroot-2018](https://github.com/gl-inet/buildroot-2018); configure-flag parity vs. shipped libraries pending |
| BlueZ 3.18.16 | GPL-2.0+ | :warning: Partial | Package & RM1 defconfig in [buildroot-2018](https://github.com/gl-inet/buildroot-2018); shipped rootfs parity audit pending |
| Janus Gateway 2.0.6 | GPL-3.0 | :warning: Partial | Package & RM1 defconfig in [buildroot-2018](https://github.com/gl-inet/buildroot-2018); shipped rootfs parity audit pending |
| glibc 2.28 | LGPL-2.1+ | :warning: Partial | External toolchain (`gcc-arm-8.3-2019.03`) bundled in [glkvm-opensdk-rv1126](https://github.com/gl-inet/glkvm-opensdk-rv1126); toolchain source/re-linking details pending <!-- cite: results/bsp_repos.toml#sdk_toolchains --> |
| Buildroot 2018.02-rc3 | GPL-2.0+ | :warning: Partial | [RM1 defconfig & `board/rockchip/` overlay published](https://github.com/gl-inet/buildroot-2018) with [SDK build scripts](https://github.com/gl-inet/glkvm-opensdk-rv1126); shipped rootfs parity audit pending <!-- cite: results/bsp_repos.toml#buildroot_rm1_defconfig_found --> <!-- cite: results/bsp_repos.toml#buildroot_board_overlay_present --> |
| KVMD Application | GPL-3.0 | :white_check_mark: [Yes](https://github.com/gl-inet/glkvm) | |

Users have [requested source code on the GL.iNet forum](https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955). GL.iNet has since published RM1 board configs and the `glkvm-opensdk-rv1126` SDK wrapper, but U-Boot 2017.09 and the missing compiled-in kernel drivers (`lt6911c`, `gl_hw_info`) remain open GPL compliance gaps.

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
