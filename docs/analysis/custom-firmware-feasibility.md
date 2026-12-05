# RKFW Firmware Container & Custom Image Feasibility

[← Analysis Reports](SUMMARY.md)

---

Binary format analysis of the Rockchip `RKFW`/`RKAF` update image container, embedded GPT partition table, integrity checksums, and feasibility assessment for flashing independently reconstructed firmware on the GL.iNet Comet (GL-RM1).

**Firmware:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/rkfw.toml#firmware_file -->
**Sources:**
- [scripts/analyze_rkfw.py](../../scripts/analyze_rkfw.py) → [results/rkfw.toml](../../results/rkfw.toml)
- [results/secure_boot.toml](../../results/secure_boot.toml)
- [results/config_reconstruction.toml](../../results/config_reconstruction.toml)

---

## RKFW Outer Container Header

Parsed directly from the first 102 bytes (`0x66`) of the firmware image (`273,547,736` bytes total) <!-- cite: results/rkfw.toml#rkfw_header_size, results/rkfw.toml#firmware_size -->:

| Field | Value |
|-------|-------|
| **Magic** | `RKFW` <!-- cite: results/rkfw.toml#rkfw_magic --> |
| **Header Size** | 102 bytes (`0x66`) <!-- cite: results/rkfw.toml#rkfw_header_size, results/rkfw.toml#loader_offset_hex --> |
| **Version / Code** | `0x08010000` / `0x01060005` <!-- cite: results/rkfw.toml#rkfw_version_hex, results/rkfw.toml#rkfw_code_hex --> |
| **Build Timestamp** | `2025-11-28T15:33:40` <!-- cite: results/rkfw.toml#build_timestamp --> |
| **Target Chip** | `0x31313236` (ASCII `1126` → Rockchip RV1126) <!-- cite: results/rkfw.toml#chip_id_hex, results/rkfw.toml#chip_id_ascii --> |
| **MiniLoaderAll** | Offset `0x66`, size `289,102` bytes, magic `BOOT` <!-- cite: results/rkfw.toml#loader_offset_hex, results/rkfw.toml#loader_size, results/rkfw.toml#loader_magic --> |
| **Embedded RKAF** | Offset `0x469b4`, size `273,258,500` bytes, magic `RKAF` <!-- cite: results/rkfw.toml#rkaf_offset_hex, results/rkfw.toml#rkaf_size, results/rkfw.toml#rkaf_magic --> |
| **RKAF Identity** | Model `RM1`, Machine ID `007`, Manufacturer `RV1126` <!-- cite: results/rkfw.toml#rkaf_model, results/rkfw.toml#rkaf_machine_id, results/rkfw.toml#rkaf_manufacturer --> |
| **RKFW Signed Flag** | `false` (unsigned container) <!-- cite: results/rkfw.toml#rkfw_signed_flag --> |
| **Trailing MD5** | `61f02b5c198549d419682a83fe8d0787` (`md5_verified = true`) <!-- cite: results/rkfw.toml#trailer_md5, results/rkfw.toml#md5_verified --> |

---

## Embedded RKAF Partition Entries (11 Entries)

Each 112-byte entry inside the embedded `RKAF` archive maps a logical partition image to its archive offset and eMMC sector target <!-- cite: results/rkfw.toml#rkaf_entry_count, results/rkfw.toml#entries -->:

| Partition | Archive Path | RKAF Offset | NAND Addr (sectors) | Byte Size |
|-----------|--------------|-------------|---------------------|-----------|
| `package-file` | `package-file` | `0x800` | `0xffffffff` | 812 <!-- cite: results/rkfw.toml#entries --> |
| `bootloader` | `Image/MiniLoaderAll.bin` | `0x1000` | `0xffffffff` | 289,102 <!-- cite: results/rkfw.toml#entries --> |
| `parameter` | `Image/parameter.txt` | `0x48000` | `0x0` | 557 <!-- cite: results/rkfw.toml#entries --> |
| `uboot` | `Image/uboot.img` | `0x48800` | `0x4000` | 4,194,304 <!-- cite: results/rkfw.toml#entries --> |
| `misc` | `Image/misc.img` | `0x448800` | `0x6000` | 49,152 <!-- cite: results/rkfw.toml#entries --> |
| `boot` | `Image/boot.img` | `0x454800` | `0x8000` | 8,575,488 <!-- cite: results/rkfw.toml#entries --> |
| `recovery` | `Image/recovery.img` | `0xc82800` | `0x18000` | 16,911,360 <!-- cite: results/rkfw.toml#entries --> |
| `rootfs` | `Image/rootfs.img` | `0x1ca3800` | `0x38000` | 231,694,336 <!-- cite: results/rkfw.toml#entries --> |
| `oem` | `Image/oem.img` | `0xf999800` | `0xb8000` | 6,291,456 <!-- cite: results/rkfw.toml#entries --> |
| `userdata` | `Image/userdata.img` | `0xff99800` | `0x118000` | 5,242,880 <!-- cite: results/rkfw.toml#entries --> |
| `backup` | `RESERVED` | `0x0` | `0x28000` | 0 <!-- cite: results/rkfw.toml#entries --> |

---

## Embedded `parameter.txt` GPT Partition Table (10 Partitions)

Decoded from the `PARM` binary block (`FIRMWARE_VER: 8.1`, `MACHINE_MODEL: RM1`, `TYPE: GPT`, rootfs UUID `614e0000-0000-4b53-8000-1d28000054a9`) <!-- cite: results/rkfw.toml#parameter_firmware_ver, results/rkfw.toml#parameter_machine_model, results/rkfw.toml#parameter_partition_type, results/rkfw.toml#parameter_rootfs_uuid, results/rkfw.toml#gpt_partition_count -->:

| Partition | Start Sector | Size (sectors) | Size (MiB) | Updated by RKFW? |
|-----------|--------------|----------------|------------|------------------|
| `uboot` | `0x00004000` | `0x00002000` | 4.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `misc` | `0x00006000` | `0x00002000` | 4.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `boot` | `0x00008000` | `0x00010000` | 32.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `recovery` | `0x00018000` | `0x00010000` | 32.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `backup` | `0x00028000` | `0x00010000` | 32.0 | Reserved <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `rootfs` | `0x00038000` | `0x00080000` | 256.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `oem` | `0x000b8000` | `0x00060000` | 192.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `userdata` | `0x00118000` | `0x00200000` | 1024.0 | Yes <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `factory` | `0x00318000` | `0x00000800` | 1.0 | **Preserved** (device MAC/SN/tokens) <!-- cite: results/rkfw.toml#gpt_partitions --> |
| `media:grow` | `0x00318800` | `-` (remainder) | Grow | **Preserved** (user media/ISOs) <!-- cite: results/rkfw.toml#gpt_partitions --> |

---

## Custom Firmware Feasibility Assessment

Combining the RKFW container audit with `results/secure_boot.toml` and `results/uboot.toml`:

1. **OTA Update Container Integrity (MD5 only — High Feasibility):**
   - `rkfw_signed_flag` is `false` <!-- cite: results/rkfw.toml#rkfw_signed_flag -->.
   - Integrity is verified solely by the trailing 32-byte ASCII MD5 (`61f02b5c198549d419682a83fe8d0787`) over all preceding bytes <!-- cite: results/rkfw.toml#trailer_md5, results/rkfw.toml#md5_verified -->.
   - U-Boot explicitly contains `"md5 : not support sign image."` <!-- cite: results/uboot.toml#supported_commands -->.
2. **FIT Image Signatures (`sha256,rsa2048` / `"dev"` key — Needs On-Device OTP Check):**
   - Both bootloader and kernel FIT headers carry Rockchip's default `sha256,rsa2048` signature nodes with `key-name-hint = "dev"` <!-- cite: results/rkfw.toml#fit_signature_algorithm, results/rkfw.toml#fit_key_name, results/secure_boot.toml#bootloader_signature -->.
   - Rockchip SDK templates include `"dev"` key signatures by default even when hardware OTP secure boot fuses are unblown. Whether retail GL-RM1 units have OTP secure boot fused must be verified once via UART boot log (`## Verified-boot: 0` vs `1`) or `rkdeveloptool` on physical hardware (tracked in hardware issue `#18`) <!-- cite: results/secure_boot.toml#uboot_key_findings -->.
3. **Preserving `factory` Calibration Data:**
   - The `factory` partition at sector `0x00318000` (1 MiB) stores per-device MAC, serial number, and certificates read by `gl_hw_info` <!-- cite: results/rkfw.toml#gpt_partitions -->. Any custom flashing workflow must **back up and preserve** `factory` before writing GPT or full images.
4. **Conclusion:**
   - **Rootfs/userspace customization:** Directly feasible by repacking `Image/rootfs.img` into `RKAF`/`RKFW` with an updated trailing MD5 (because rootfs SquashFS is not covered by FIT signatures).
   - **Full custom kernel/U-Boot image:** Feasible via the public `glkvm-opensdk-rv1126` + `diy/kernel/` clean-room drivers once on-device UART confirms `Verified-boot: 0` (unfused OTP).

---

## Verification

Reproduce all container and partition findings:

```bash
nix develop --command uv run python3 scripts/analyze_rkfw.py --write
```
