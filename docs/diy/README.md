# Independent Clean-Room Reconstruction Track ("Don't Wait on Upstream")

This directory documents clean-room specifications and drop-in GPL-2.0 kernel patches derived strictly from black-box analysis scripts in `scripts/`, enabling independent open-source builds for the GL.iNet Comet (GL-RM1) even for legally required GPL components that GL.iNet has not yet released.

## Status Summary

| Target | License | Upstream Status | DIY Artifact | Verification Status |
|---|---|---|---|---|
| **RM1 v1.7.2 DTB parity** | GPL-2.0 | 15 semantic diffs vs. `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> | [rv1126-gl-rm1-v1.7.2-parity.dtsi](../../diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi) | **Compile-verified (`cpp + dtc`): 15 → 0 semantic diffs** |
| **`gl_hw_info` driver** | GPL-2.0 | Missing from `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#missing_driver_count --> | [Spec](gl-hw-info-spec.md) · [gl_hw_info.c](../../diy/kernel/drivers/misc/gl_hw_info.c) | Spec & reference Linux 4.19 C implementation complete (12/12 functions, 14 procfs keys) <!-- cite: results/kernel_drivers.toml#gl_hw_info_function_count --> |
| **`lt6911c` HDMI bridge driver** | GPL-2.0 | Missing from `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#missing_driver_count --> | [Spec](lt6911c-spec.md) | Full I2C register sequence, 6 modes, 8 sysfs attrs, and 29-function call graph recovered; C implementation ready to build & test on hardware <!-- cite: results/kernel_drivers.toml#lt6911c_custom_function_count --> |
| **`uStreamer 6.37` RV1126 encoder** | GPL-3.0 | Missing from all GL.iNet repos <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> | Planned | 305 RV1126 strings & 3 encoder markers (`rv1126_{h264,h265,mjpeg}_encoder`) over `libeasymedia.so.1` identified <!-- cite: results/buildroot_upstream.toml#ustreamer_rv1126_encoder_markers --> |
| **U-Boot 2017.09** | GPL-2.0+ | Unpublished <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> | Deferred until hardware access | Serial/maskrom recovery recommended before testing custom bootloader builds |

## Reproducing All Underlying Data

```bash
nix develop
uv run python3 scripts/analyze_kernel_upstream.py --write
uv run python3 scripts/analyze_kernel_drivers.py --write
uv run python3 scripts/analyze_buildroot_upstream.py --write
```
