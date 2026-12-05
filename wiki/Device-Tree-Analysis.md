
# Device Tree Analysis

Analysis of GL.iNet Comet (RM1) device tree compared to reference Rockchip EVB design.

## Device Identification

The kernel device tree identifies the hardware as:

- **Model**: Rockchip RV1126 EVB DDR3 V13 Board[^1]
- **Compatible**: rockchip,rv1126-evb-ddr3-v13[^2]
- **Reference Board**: Rockchip RV1126 EVB DDR3 V13 Board[^3]

## Customization Level

Minimal customization from reference design.

## Analysis

The GL.iNet firmware's device tree shows:
- Model name changed to "Rockchip RV1126 EVB DDR3 V13 Board" (product-specific identifier)
- Compatible string maintained as "rockchip,rv1126-evb-ddr3-v13" (hardware compatibility identifier)
- This indicates GL.iNet is using the Rockchip RV1126 EVB DDR3 V13 Board hardware design with minimal modifications

## GPL Compliance Implications

Device tree uses GPL-2.0+ licensed Rockchip sources. Firmware model='Rockchip RV1126 EVB DDR3 V13 Board', compatible='rockchip,rv1126-evb-ddr3-v13' (customization level: minimal).

## Reference Sources

The reference Rockchip device tree sources are available at:

- [rv1126-evb-ddr3-v13.dts](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126-evb-ddr3-v13.dts)
- [rv1126.dtsi](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126.dtsi)
- [rv1126-evb-v13.dtsi](https://gitlab.com/firefly-linux/kernel/-/blob/rv1126_rv1109/linux_release_v2.2.5g/arch/arm/boot/dts/rv1126-evb-v13.dtsi)

These files are licensed under GPL-2.0+ or MIT, as documented in their SPDX headers.

## Methodology

This analysis was performed by:
1. Extracting device tree blob (DTB) from firmware
2. Decompiling DTB to device tree source (DTS) using `dtc`
3. Comparing with reference Rockchip EVB DTS from Firefly kernel repository
4. Identifying customizations via diff analysis

---


## Sources

[^1]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed 'model = ' property from output/dtb/kernel-fit.dts`
[^2]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed 'compatible = ' property from output/dtb/kernel-fit.dts`
[^3]: [scripts/analyze_device_tree_diff.py](../scripts/analyze_device_tree_diff.py) - `parsed model from output/test/rv1126-evb-ddr3-v13.dts`