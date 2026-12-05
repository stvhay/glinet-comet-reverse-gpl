
# Device Tree Analysis

Analysis of GL.iNet Comet (RM1) device tree compared to both the reference Rockchip EVB design and GL.iNet's published `gl-inet/kernel-4.19` DTS (`arch/arm/boot/dts/rv1126-gl-rm1.dts`) <!-- cite: results/kernel_upstream.toml#upstream_dts_path -->.

## Device Identification

The kernel device tree identifies the hardware as:

- **Model**: Rockchip RV1126 EVB DDR3 V13 Board[^1]
- **Compatible**: rockchip,rv1126-evb-ddr3-v13[^2]
- **Reference Board**: Rockchip RV1126 EVB DDR3 V13 Board[^3]

## Upstream GL.iNet DTS Parity Audit

Comparing the shipped v1.7.2 DTB against `arch/arm/boot/dts/rv1126-gl-rm1.dts` in `gl-inet/kernel-4.19` (`205a688f5b806c8e1795ca94a9717e557ba2b474`) <!-- cite: results/kernel_upstream.toml#upstream_dts_path, results/kernel_upstream.toml#upstream_kernel_commit -->:

| Metric | Value |
|--------|-------|
| **Upstream DTS compiles cleanly** | True <!-- cite: results/kernel_upstream.toml#upstream_dts_compiles --> |
| **Shipped DTB node count** | 496 <!-- cite: results/kernel_upstream.toml#shipped_dtb_node_count --> |
| **Upstream DTS node count** | 720 <!-- cite: results/kernel_upstream.toml#upstream_dtb_node_count --> |
| **Semantic property differences** | 15 <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count --> |
| **Missing compiled-in kernel drivers** | 2 (`lt6911c`, `gl_hw_info`) <!-- cite: results/kernel_upstream.toml#missing_driver_count --> |

A clean-room DTSI parity overlay closing the 15 semantic property differences is maintained in [diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi](https://github.com/stvhay/glinet-comet-reverse-gpl/blob/main/diy/kernel/rv1126-gl-rm1-v1.7.2-parity.dtsi) <!-- cite: results/kernel_upstream.toml#semantic_property_diff_count -->.

## Reference Board Baseline

- **Baseline customization vs. EVB**: Minimal customization from Rockchip RV1126 EVB DDR3 V13 Board
- **GPL Compliance Implications**: Device tree uses GPL-2.0+ licensed Rockchip sources. Firmware model='Rockchip RV1126 EVB DDR3 V13 Board', compatible='rockchip,rv1126-evb-ddr3-v13' (customization level: minimal).

### Reference Sources

The reference Rockchip device tree sources are available at:

- [rv1126-evb-ddr3-v13.dts](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126-evb-ddr3-v13.dts)
- [rv1126.dtsi](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126.dtsi)
- [rv1126-evb-v13.dtsi](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126-evb-v13.dtsi)

These files are licensed under GPL-2.0+ or MIT, as documented in their SPDX headers.

## Methodology

This analysis was performed by:
1. Extracting device tree blobs (DTB) from firmware and decompiling with `dtc`
2. Diffing against reference Rockchip EVB DTS (`scripts/analyze_device_tree_diff.py`)
3. Compiling and semantically diffing against `gl-inet/kernel-4.19` (`scripts/analyze_kernel_upstream.py`)

---


## Sources

[^1]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed 'model = ' property from output/dtb/kernel-fit.dts`
[^2]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed 'compatible = ' property from output/dtb/kernel-fit.dts`
[^3]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed model from output/test/rv1126-evb-ddr3-v13.dts`
