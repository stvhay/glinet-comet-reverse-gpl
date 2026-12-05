# Independent Clean-Room Reconstruction Track ("Don't Wait on Upstream")

This directory documents clean-room specifications and drop-in GPL-2.0 kernel patches derived strictly from black-box analysis scripts in `scripts/`, enabling independent open-source builds for the GL.iNet Comet (GL-RM1) even for legally required GPL components that GL.iNet has not yet released.

## Status Summary

| Target | License | Upstream Status | DIY Artifact | Verification Status |
|---|---|---|---|---|
| **RM1 v1.7.2 DTB parity** | GPL-2.0 | 15 semantic diffs vs. `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> | [rv1126-gl-rm1-v1.7.2-parity.dtsi](../../diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi) | **Compile-verified (`cpp + dtc`): 15 → 0 semantic diffs** |
| **`gl_hw_info` driver** | GPL-2.0 | Missing from `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#missing_driver_count --> | [Spec](gl-hw-info-spec.md) · [gl_hw_info.c](../../diy/kernel/drivers/misc/gl_hw_info.c) | Spec & reference Linux 4.19 C implementation complete (12/12 functions, 14 procfs keys) <!-- cite: results/kernel_drivers.toml#gl_hw_info_function_count --> |
| **`lt6911c` HDMI bridge driver** | GPL-2.0 | Missing from `gl-inet/kernel-4.19` <!-- cite: results/kernel_upstream.toml#missing_driver_count --> | [Spec](lt6911c-spec.md) · [lt6911c.c](../../diy/kernel/drivers/media/i2c/lt6911c.c) | Full I2C register sequence, 6 modes, 8 sysfs attrs, 29-function call graph, and clean-room Linux 4.19 C driver complete (pending live hardware test) <!-- cite: results/kernel_drivers.toml#lt6911c_custom_function_count --> |
| **`uStreamer 6.37` RV1126 encoder** | GPL-3.0 | Missing from all GL.iNet repos <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot --> | [Spec](ustreamer-rv1126-spec.md) | Complete DWARF struct/enum spec, 11 RV1126 functions, 19 `RK_MPI_*` imports, 6 CLI flags, and `/proc/gl-hw-info/hdmipatch` → `/sys/bus/i2c/devices/%s/resolution` integration mapped <!-- cite: results/ustreamer_rv1126.toml#rv1126_function_count --> <!-- cite: results/ustreamer_rv1126.toml#rk_mpi_import_count --> |
| **U-Boot 2017.09** | GPL-2.0+ | Unpublished <!-- cite: results/bsp_repos.toml#sdk_uboot_present --> | Deferred until hardware access | Serial/maskrom recovery recommended before testing custom bootloader builds |

## Reproducing All Underlying Data

```bash
nix develop
uv run python3 scripts/analyze_kernel_upstream.py --write
uv run python3 scripts/analyze_kernel_drivers.py --write
uv run python3 scripts/analyze_buildroot_upstream.py --write
uv run python3 scripts/analyze_ustreamer.py --write
```
