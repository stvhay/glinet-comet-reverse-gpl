# Firmware Analysis Reports

[← Back to README](../../README.md) · [GPL Compliance Analysis →](../GPL-COMPLIANCE-ANALYSIS.md)

---

These reports document what we found by extracting and analyzing the GL.iNet Comet firmware.

**Firmware:** glkvm-RM1-1.7.2-1128-1764344791.img <!-- cite: results/binwalk.toml#firmware_file -->
**Platform:** Rockchip RV1126, Linux 4.19.111, Buildroot 2018.02-rc3 <!-- cite: results/rootfs.toml#kernel_version -->

## Key Components

| Component | Version | License | Details |
|-----------|---------|---------|---------|
| Linux Kernel | 4.19.111 | GPL-2.0 | [kernel-version.md](kernel-version.md) | <!-- cite: results/rootfs.toml#kernel_version -->
| U-Boot | 2017.09 | GPL-2.0+ | [uboot-version.md](uboot-version.md) | <!-- cite: results/uboot.toml#version -->
| BusyBox | 1.27.2 | GPL-2.0 | [gpl-binaries.md](gpl-binaries.md) | <!-- cite: results/rootfs.toml#busybox_version -->

## License Analysis

- [Automated License Detection](licenses.md) — Licenses identified in binaries and metadata
- [GPL Binaries](gpl-binaries.md) — BusyBox, coreutils, and other GPL-licensed tools
- [License Files](license-files.md) — License and copyright files found in filesystem

## System Components

- [Kernel Version](kernel-version.md) — Linux kernel version from module vermagic
- [Kernel Modules](kernel-modules.md) — Loadable kernel modules (.ko files)
- [U-Boot Version](uboot-version.md) — Bootloader version and build info
- [Shared Libraries](packages.md) — System libraries (.so files)
- [Build Info](build-info.md) — OS release and build configuration

## Device Internals

- [Boot Process](boot-process.md) — Boot chain, partitions, FIT images
- [Device Trees](device-trees.md) — Hardware configuration from DTBs
- [Network Services](network-services.md) — Running services and attack surface
- [Web API & Authentication](web-api.md) — KVMD HTTP/WebSocket endpoints, nginx auth, GL.iNet extensions
- [USB HID Gadget](usb-hid-gadget.md) — OTG configfs, HID report descriptors, keymaps
- [ATX Power Control](atx-power-control.md) — USB CDC-ACM ATX MCU protocol and Fingerbot dongle
- [Proprietary Blobs](proprietary-blobs.md) — Rockchip closed-source libraries
- [Flashing Methods](flashing-methods.md) — How to flash custom firmware

## Build Reproduction & Hardware Tooling

- [SDK Assembly & Build Reconstruction](sdk-assembly.md) — Public SDK repos, reconstructed defconfigs, and remaining source gaps
- [RKFW & Custom Firmware Feasibility](custom-firmware-feasibility.md) — RKFW/RKAF container format, GPT layout, MD5 verification, and flashing feasibility
- [Hardware Interfaces & Capture Procedures](hardware-interfaces.md) — UART boot capture (`picocom`), `rkdeveloptool`, and `sigrok-cli` procedures
- [Clean-Room DIY Reconstruction](../diy/README.md) — Clean-room kernel driver specs (`gl_hw_info`, `lt6911c`), `uStreamer` spec, and DTSI parity overlay

## Firmware Structure

- [Binwalk Scan](binwalk-scan.md) — Firmware layout and embedded files
- [Extracted Files](extracted-files.md) — Extracted filesystem and binary inventory

## Reference Documentation

Background information (not specific to this firmware):

- [Rockchip Boot Chain](../reference/rockchip-boot-chain.md)
- [Rockchip Secure Boot](../reference/rockchip-secure-boot.md)
- [Rockchip License Info](../reference/rockchip-license-info.md)
- [GPL Compliance Requirements](../reference/gpl-compliance.md)
