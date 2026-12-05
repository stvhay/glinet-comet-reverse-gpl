# Clean-Room Specification: `gl_hw_info` Platform Driver

**Status:** Clean-room specification & reference GPL-2.0 implementation complete (`diy/kernel/drivers/misc/gl_hw_info.c`).
**Target Kernel:** Linux 4.19.111 (`gl-inet/kernel-4.19`, Rockchip RV1126 / GL-RM1). <!-- cite: results/rootfs.toml#kernel_version -->
**Evidence Source:** Automated `kallsyms` + ARM32 `BL`/`MOVW`/`MOVT` extraction from shipped v1.7.2 `vmlinux` (`scripts/analyze_kernel_drivers.py` → `results/kernel_drivers.toml`). <!-- cite: results/kernel_drivers.toml#kallsyms_symbol_count -->

---

## 1. Purpose & Compliance Context

The shipped GL-RM1 kernel (`output/kernel/boot-kernel.bin`) compiles in a small platform driver (`gl_hw_info`, 12 functions, 2,456 bytes total) that is **absent from `gl-inet/kernel-4.19` C sources**. <!-- cite: results/kernel_upstream.toml#missing_driver_count --> <!-- cite: results/kernel_drivers.toml#gl_hw_info_function_count --> <!-- cite: results/kernel_drivers.toml#gl_hw_info_total_bytes -->

Userspace boot scripts (notably `/etc/init.d/S24glhwinfo`) depend on `/proc/gl-hw-info/device_mac` and related `/proc/gl-hw-info/*` files to configure `eth0`'s MAC address and identify the hardware model and factory provisioning data. <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->

This specification documents the exact hardware, Device Tree, storage, and procfs contract so a clean-room GPL-2.0 implementation can be built directly into `gl-inet/kernel-4.19` without waiting on upstream.

---

## 2. Device Tree Binding (`/gl_hw`)

The driver matches `compatible = "gl-hw-info"` on the root `/gl_hw` node (already present in `gl-inet/kernel-4.19`'s `arch/arm/boot/dts/rv1126-gl-rm1.dts` and the shipped v1.7.2 DTB): <!-- cite: results/bsp_repos.toml#kernel_rm1_dts_found -->

```dts
gl_hw {
    compatible = "gl-hw-info";
    model = "rm1";
    hdmipatch = "1-002b";
    usb_pid = "1";
    wan = "eth0";
    flash_size = <0x2000>; /* MiB */

    factory_data {
        device_mac    = "/dev/mmcblk0p9", "0x0a";
        device_ddns   = "/dev/mmcblk0p9", "0x10";
        device_sn_bak = "/dev/mmcblk0p9", "0x20";
        device_sn     = "/dev/mmcblk0p9", "0x30";
        country_code  = "/dev/mmcblk0p9", "0x88";
        device_token  = "/dev/mmcblk0p9", "0x100";
        dev_token     = "/dev/mmcblk0p9", "0x120";
        test_token    = "/dev/mmcblk0p9", "0x140";
        device_token2 = "/dev/mmcblk0p9", "0x160";
        custom_token  = "/dev/mmcblk0p9", "0x180";
        device_cert   = "/dev/mmcblk0p9", "0x1000";
    };
};
```

Each property under `factory_data` is a 2-element string tuple: `(device_path, byte_offset_string)`.

---

## 3. Driver Architecture (12 Functions Recovered)

All 12 functions in the shipped driver object (`results/kernel_drivers.toml#gl_hw_info_functions`): <!-- cite: results/kernel_drivers.toml#gl_hw_info_function_count -->

| Function | Size | Role |
|---|---:|---|
| `gl_hw_info_init` | 52 B | Creates `/proc/gl-hw-info` via `proc_init_gl_hw_info()`, registers platform driver; removes proc dir on failure | <!-- cite: results/kernel_drivers.toml#gl_hw_info_functions -->
| `proc_init_gl_hw_info` | 52 B | Calls `proc_mkdir("gl-hw-info", NULL)` |
| `proc_remove_gl_hw_info` | 28 B | Calls `proc_remove(gl_hw_dir)` |
| `create_proc_node` | 48 B | Calls `proc_create_data(name, 0, gl_hw_dir, &proc_fops, data)` |
| `proc_open` | 36 B | `single_open(file, proc_show, PDE_DATA(inode))` |
| `proc_show` | 28 B | `seq_printf(m, "%s\n", (const char *)m->private)` |
| `parse_value` | 580 B | Reads `(dev_name, offset_str)` from DTS node; reads `len` bytes from `/dev/mmc*` via block page cache (`blkdev_get_by_path` / `name_to_dev_t` + `blkdev_get_by_dev`, `read_cache_page`) or MTD (`get_mtd_device_nm`, `mtd_read`) | <!-- cite: results/kernel_drivers.toml#gl_hw_info_functions -->
| `__make_device_token` | 148 B | Reads 32-byte token into static slot; clears to empty if all bytes are `0xff` (unprogrammed flash); exposes non-empty string at `/proc/gl-hw-info/<name>` |
| `lookup_country` | 76 B | Validates big-endian 2-byte ASCII ISO 3166-1 alpha-2 country code against a 247-entry table (including `"00"`); returns code string or `""` | <!-- cite: results/kernel_drivers.toml#gl_hw_info_country_count -->
| `make_factory_data` | 964 B | Parses all factory data fields and creates corresponding `/proc/gl-hw-info/*` entries | <!-- cite: results/kernel_drivers.toml#gl_hw_info_functions -->
| `gl_hw_info_probe` | 420 B | Processes `factory_data`, formats `flash_size` (`"%d MiB"`), and exports remaining `/gl_hw` properties as strings (or `"True"` if non-string/boolean) |
| `gl_hw_info_remove` | 24 B | Logs `"remove gl_hw_info\n"` |

---

## 4. Factory Data Field Specification (`/proc/gl-hw-info/*`) <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->

All 14 factory-data procfs keys recovered from `make_factory_data` (`results/kernel_drivers.toml#gl_hw_info_proc_entries`): <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->

| Procfs Entry | Read Size | Validation & Formatting |
|---|---:|---|
| `device_mac` | 6 B | Must be unicast (`!(mac[0] & 0x01)`) and non-zero; formatted via `snprintf(buf, 18, "%pM", mac)` | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `device_ddns` | 7 B | Created if `buf[0] != '\0'` |
| `device_sn` | 16 B | Created if `buf[0] != '\0'` |
| `device_sn_bak` | 16 B | Created if `buf[0] != '\0'` |
| `device_token` | 32 B | Via `__make_device_token`; ignored if all `0xff` or empty | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `dev_token` | 32 B | Via `__make_device_token`; ignored if all `0xff` or empty | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `test_token` | 32 B | Via `__make_device_token`; ignored if all `0xff` or empty | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `device_token2` | 32 B | Via `__make_device_token`; ignored if all `0xff` or empty | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `custom_token` | 32 B | Via `__make_device_token`; ignored if all `0xff` or empty | <!-- cite: results/kernel_drivers.toml#gl_hw_info_proc_entries -->
| `device_cert` / `device_key` | 4096 B | Single PEM buffer split at `"-----BEGIN PRIVATE KEY-----"`; trailing `\n` stripped from both cert and key before creating both proc nodes |
| `country_code` | 2 B | Validated via `lookup_country()`; exposes 2-char ISO code or `""` |
| `device_submodel` | 16 B | Optional DTS property; NUL-terminated up to 16 chars |
| `firmware_type` | 2 B | Optional DTS property; exposes `"2b"` if matched, otherwise `"2c"` |

### Generic `/gl_hw` Node Properties
`gl_hw_info_probe` additionally:
1. Reads `u32 flash_size` and exposes `/proc/gl-hw-info/flash_size` formatted as `"%u MiB"` (on RM1: `0x2000` → `"8192 MiB"`). <!-- cite: results/kernel_drivers.toml#gl_hw_info_functions -->
2. Walks `np->properties`, skipping `name`, `compatible`, `#address-cells`, `#size-cells`, and `flash_size`. Any NUL-terminated string property (`strnlen(val, len) < len`) is exposed verbatim (`model` = `"rm1"`, `hdmipatch` = `"1-002b"`, `usb_pid` = `"1"`, `wan` = `"eth0"`); non-string or empty boolean properties are exposed as `"True"`.

---

## 5. Reference Clean-Room Implementation

See [gl_hw_info.c](../../diy/kernel/drivers/misc/gl_hw_info.c) for a standalone GPL-2.0 Linux 4.19 driver implementing this specification, suitable for drop-in integration into `gl-inet/kernel-4.19` under `drivers/misc/`.
