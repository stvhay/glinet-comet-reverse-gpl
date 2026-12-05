# Boot Process and Partition Layout

[← Analysis Reports](SUMMARY.md)

---

The Comet uses a Rockchip RV1126 SoC with GPT partitioning and FIT images containing bootloader, kernel, and recovery components. For the byte-exact RKFW/RKAF container and flashing audit, see [RKFW & Custom Firmware Feasibility](custom-firmware-feasibility.md).

## Hardware Platform

| Property | Value |
|----------|-------|
| SoC | Rockchip RV1126 |
| Architecture | ARM Cortex-A7 (32-bit) |
| Storage | eMMC (GPT) <!-- cite: results/rkfw.toml#parameter_partition_type --> |
| Device Tree | `rockchip,rv1126-evb-ddr3-v13` <!-- cite: results/device_trees.toml#device_trees --> |

## Component Versions

| Component | Version | Source |
|-----------|---------|--------|
| U-Boot | `U-Boot 2017.09-gfd8bfa2acd-dirty #vscode` | Binary strings <!-- cite: results/uboot.toml#version --> |
| Linux Kernel | 4.19.111 | Module vermagic <!-- cite: results/rootfs.toml#kernel_version --> |
| Buildroot | 2018.02-rc3-gd56bbacb | `/etc/os-release` <!-- cite: results/rootfs.toml#buildroot_version --> |
| OP-TEE | Present (in U-Boot FIT) | FIT image <!-- cite: results/device_trees.toml#device_trees --> |

## Boot Chain

See [Rockchip Boot Chain](../reference/rockchip-boot-chain.md) for the standard RV1126 boot sequence.

This firmware follows that sequence: BootROM → SPL (`MiniLoaderAll.bin`) → OP-TEE → U-Boot → Kernel FIT (`boot` or `recovery`) → Initramfs → SquashFS `rootfs`.

## GPT Partition Layout (10 Partitions)

Decoded directly from the embedded `Image/parameter.txt` (`PARM` block) inside the RKFW firmware image <!-- cite: results/rkfw.toml#gpt_partition_count, results/rkfw.toml#gpt_partitions -->:

| # | Name | Start Sector | Size (MiB) | Purpose |
|---|------|--------------|------------|---------|
| 1 | `uboot` | `0x00004000` | 4.0 | Bootloader FIT (U-Boot + OP-TEE + DTB) <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 2 | `misc` | `0x00006000` | 4.0 | Boot control block / recovery mode flags <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 3 | `boot` | `0x00008000` | 32.0 | Primary Linux kernel FIT image <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 4 | `recovery` | `0x00018000` | 32.0 | Recovery Linux kernel + initramfs FIT image <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 5 | `backup` | `0x00028000` | 32.0 | Reserved backup partition <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 6 | `rootfs` | `0x00038000` | 256.0 | Read-only SquashFS root filesystem <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 7 | `oem` | `0x000b8000` | 192.0 | EXT4 OEM / vendor application data <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 8 | `userdata` | `0x00118000` | 1024.0 | EXT4 persistent user configuration <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 9 | `factory` | `0x00318000` | 1.0 | Preserved per-device calibration (MAC/SN/certs) <!-- cite: results/rkfw.toml#gpt_partitions --> |
| 10 | `media:grow` | `0x00318800` | Remaining | User media / ISO storage <!-- cite: results/rkfw.toml#gpt_partitions --> |

## FIT Image Structure

### Bootloader FIT (`uboot`)

Contains U-Boot, OP-TEE, and U-Boot device tree in a FIT container carrying Rockchip's default `sha256,rsa2048` `"dev"` signature metadata <!-- cite: results/secure_boot.toml#bootloader_signature -->:

```text
configurations/conf:
  firmware = "optee"
  loadables = "uboot"
  fdt = "fdt"
  signature: sha256,rsa2048, key="dev"
```

### Kernel & Recovery FIT (`boot` / `recovery`)

`boot.img` (`8,575,488` bytes) contains the primary kernel + DTB FIT, while `recovery.img` (`16,911,360` bytes) adds the recovery initramfs (`ramdisk`) <!-- cite: results/rkfw.toml#entries, results/device_trees.toml#device_trees -->.

## Kernel Command Line

From the shipped kernel DTB (`results/boot_process.toml#kernel_cmdline`) <!-- cite: results/boot_process.toml#kernel_cmdline -->:

```text
earlycon=uart8250,mmio32,0xff570000 console=ttyFIQ0 root=PARTUUID=614e0000-0000 rootfstype=squashfs rootwait snd_aloop.index=7
```

## Console Access

| Parameter | Value |
|-----------|-------|
| Console | `ttyFIQ0` (`serial2 = "/serial@ff570000"`) <!-- cite: results/boot_process.toml#kernel_cmdline, results/device_trees.toml#device_trees --> |
| Baud Rate | `1500000` <!-- cite: results/uboot.toml#environment_variables --> |

## See Also

- [RKFW & Custom Firmware Feasibility](custom-firmware-feasibility.md) — RKFW/RKAF format, MD5 verification, and flashing analysis
- [U-Boot Version](uboot-version.md) — Detailed bootloader analysis
- [Device Trees](device-trees.md) — Hardware configuration
- [Hardware Interfaces & Capture Procedures](hardware-interfaces.md) — UART boot log capture scripts
- [Rockchip Secure Boot](../reference/rockchip-secure-boot.md) — Signature verification details
