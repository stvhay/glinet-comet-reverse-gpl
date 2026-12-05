# USB HID Gadget Implementation

[← Analysis Reports](SUMMARY.md)

---

Static analysis of the GL.iNet Comet (GL-RM1) USB OTG composite gadget configuration, HID report descriptors, and keyboard layout support.

**Firmware:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/binwalk.toml#firmware_file -->
**Source:** [scripts/analyze_usb_hid.py](../../scripts/analyze_usb_hid.py) → [results/usb_hid.toml](../../results/usb_hid.toml)

---

## Summary of Findings

| Question | Finding |
|----------|---------|
| **Gadget configuration** | Linux USB Gadget `configfs` mounted at `/sys/kernel/config` and driven by `/etc/init.d/S50kvmd-otg` + `/usr/bin/kvmd-otg` <!-- cite: results/usb_hid.toml#configfs_mount, results/usb_hid.toml#otg_init_script, results/usb_hid.toml#otg_daemon --> |
| **USB Controller** | Rockchip RV1126 DesignWare USB3 (`dwc3`) monitored at `/sys/kernel/debug/ffd00000.dwc3/link_state` <!-- cite: results/usb_hid.toml#dwc3_link_state_path --> |
| **USB Identity** | VID `0x38eb`, PID read dynamically from `/proc/gl-hw-info/usb_pid`, Manufacturer `Glinet`, Product `Glinet Composite Device`, Serial `CAFEBABE` <!-- cite: results/usb_hid.toml#vendor_id_hex, results/usb_hid.toml#product_id_source, results/usb_hid.toml#manufacturer, results/usb_hid.toml#product, results/usb_hid.toml#serial --> |
| **Absolute mouse** | Supported on primary mouse (`/dev/hidg1`, 16-bit X/Y `0..32767`) with alternate relative mouse on `/dev/hidg2` <!-- cite: results/usb_hid.toml#primary_mouse_device, results/usb_hid.toml#mouse_alt_device --> |
| **Other USB functions** | Mass Storage (`msd.type = otg`) plus `ffs.adb`, `rndis`, `uac1`, `uac2`, `uvc` <!-- cite: results/usb_hid.toml#msd_type, results/usb_hid.toml#gadget_functions --> |
| **Shipped keymaps** | 35 X11/USB HID keymaps bundled under KVMD <!-- cite: results/usb_hid.toml#keymap_count --> |

---

## USB OTG Architecture & Init Sequence

The Comet configures its USB gadget interfaces at boot using PiKVM's `kvmd-otg` framework rather than a hard-coded legacy gadget module:

1. **Boot initialization:** `/etc/init.d/S50kvmd-otg` mounts Linux `configfs` at `/sys/kernel/config`, prepares the FunctionFS directory `/dev/usb-ffs`, and invokes `/usr/bin/kvmd-otg` to build the composite USB gadget tree <!-- cite: results/usb_hid.toml#otg_init_script, results/usb_hid.toml#configfs_mount, results/usb_hid.toml#functionfs_dir, results/usb_hid.toml#otg_daemon -->.
2. **Legacy Rockchip helper:** `/etc/init.d/S50usbdevice` is also present in the Buildroot rootfs alongside the active KVMD OTG service <!-- cite: results/usb_hid.toml#legacy_usbdevice_script -->.
3. **KVMD runtime bindings:** `/etc/kvmd/main.yaml` sets `hid.type = "otg"` and `msd.type = "otg"`, binding keyboard input to `/dev/hidg0`, primary absolute mouse input to `/dev/hidg1`, and alternate relative mouse input (`mouse_alt`) to `/dev/hidg2` <!-- cite: results/usb_hid.toml#hid_type, results/usb_hid.toml#msd_type, results/usb_hid.toml#primary_keyboard_device, results/usb_hid.toml#primary_mouse_device, results/usb_hid.toml#mouse_alt_device -->.
4. **USB link-state monitoring:** KVMD inspects `/sys/kernel/debug/ffd00000.dwc3/link_state` to detect whether the host USB link is active or suspended <!-- cite: results/usb_hid.toml#dwc3_link_state_path -->.

### USB Identity Descriptors

From `kvmd/apps/__init__.pyc`, the default USB gadget identity is:

| Field | Value |
|-------|-------|
| Vendor ID (`idVendor`) | `0x38eb` <!-- cite: results/usb_hid.toml#vendor_id_hex --> |
| Product ID (`idProduct`) | Read at runtime from `/proc/gl-hw-info/usb_pid` <!-- cite: results/usb_hid.toml#product_id_source --> |
| Manufacturer (`iManufacturer`) | `Glinet` <!-- cite: results/usb_hid.toml#manufacturer --> |
| Product (`iProduct`) | `Glinet Composite Device` <!-- cite: results/usb_hid.toml#product --> |
| Serial Number (`iSerialNumber`) | `CAFEBABE` <!-- cite: results/usb_hid.toml#serial --> |

### USB 2.0 vs USB 3.0 Note

The RV1126 SoC integrates a Synopsys DesignWare USB3 (`dwc3`) peripheral controller mapped at `ffd00000.dwc3` <!-- cite: results/usb_hid.toml#dwc3_link_state_path -->. Static firmware inspection confirms DWC3 debugfs link-state polling and composite HID/MSD/FunctionFS descriptors, while physical link-speed negotiation (USB 2.0 High-Speed vs USB 3.0 SuperSpeed) depends on board PHY wiring and host enumeration on live hardware.

---

## USB HID Report Descriptors

All 3 HID report descriptors were extracted directly from KVMD's shipped Python bytecode (`kvmd/apps/otg/hid/keyboard.pyc` and `kvmd/apps/otg/hid/mouse.pyc`) <!-- cite: results/usb_hid.toml#descriptor_count, results/usb_hid.toml#descriptors -->:

| Function | Device Node | Protocol | Subclass | Report Length | Descriptor Length |
|----------|-------------|----------|----------|---------------|-------------------|
| `keyboard_boot` | `/dev/hidg0` <!-- cite: results/usb_hid.toml#primary_keyboard_device --> | 1 (Keyboard) | 1 (Boot) | 8 bytes | 65 bytes <!-- cite: results/usb_hid.toml#descriptors --> |
| `mouse_absolute` | `/dev/hidg1` <!-- cite: results/usb_hid.toml#primary_mouse_device --> | 0 (None) | 0 (None) | 7 bytes | 58 bytes <!-- cite: results/usb_hid.toml#descriptors --> |
| `mouse_relative` | `/dev/hidg2` <!-- cite: results/usb_hid.toml#mouse_alt_device --> | 2 (Mouse) | 1 (Boot) | 5 bytes | 46 bytes <!-- cite: results/usb_hid.toml#descriptors --> |

### 1. Boot Keyboard (`keyboard_boot`)

Standard USB HID boot-protocol keyboard supporting BIOS/UEFI and OS environments:
- **Input report (8 bytes):** 1 byte modifier bitmask (`0xE0`–`0xE7`), 1 reserved constant byte, 6-key rollover array (`0x00`–`0xFF`) <!-- cite: results/usb_hid.toml#descriptors -->.
- **Output report (1 byte):** 5 keyboard LED indicator bits (Num Lock, Caps Lock, Scroll Lock, Compose, Kana) plus 3 constant padding bits <!-- cite: results/usb_hid.toml#descriptors -->.

```text
05010906a101050719e029e71500250175019508810295017508810195057501
050819012905910295017503910195067508150026ff00050719002aff008100c0
```

### 2. Absolute Mouse (`mouse_absolute`)

Default desktop pointer device enabling 1:1 cursor tracking without acceleration drift:
- **Input report (6 bytes base / 7 bytes with horizontal wheel):** 8-button bitmask (1 byte), 16-bit unsigned absolute X coordinate (`0..32767`, 2 bytes little-endian), 16-bit unsigned absolute Y coordinate (`0..32767`, 2 bytes little-endian), and 8-bit signed relative vertical wheel (`-127..127`, 1 byte), plus 1 byte when the horizontal wheel item is appended <!-- cite: results/usb_hid.toml#descriptors, results/usb_hid.toml#horizontal_wheel_descriptor_hex -->.

```text
05010902a1010901a10005091901290815002501950875018102050109300931
16000026ff7f75109502810209381581257f750895018106c0c0
```

### 3. Relative Mouse (`mouse_relative`)

Alternate boot-protocol relative pointer (`mouse_alt` on `/dev/hidg2`) for BIOS/UEFI menus, Linux text consoles, and hosts that reject non-boot absolute pointers <!-- cite: results/usb_hid.toml#mouse_alt_device, results/usb_hid.toml#descriptors -->:
- **Input report (4 bytes base / 5 bytes with horizontal wheel):** 8-button bitmask (1 byte), 8-bit signed relative X, Y, and vertical wheel (`-127..127`) <!-- cite: results/usb_hid.toml#descriptors -->.

```text
05010902a1010901a10005091901290815002501950875018102050109300931
09381581257f750895038106c0c0
```

### 4. Horizontal Wheel Extension (`AC Pan`)

Both mouse descriptors optionally append the Consumer Page (`0x0C`) `AC Pan` (`0x0238`) 8-bit relative horizontal scroll descriptor before the closing collection tags (`c0c0`), adding 1 byte to the mouse report length <!-- cite: results/usb_hid.toml#horizontal_wheel_descriptor_hex -->:

```text
050c0a38021581257f750895018106
```

---

## Other Emulated USB Functions & Plugins

Beyond HID keyboard and mouse, the firmware supports additional USB gadget functions and KVMD HID backend plugins:

- **Mass Storage (`msd.type = "otg"`):** Emulates USB flash/CD-ROM storage over OTG configfs <!-- cite: results/usb_hid.toml#msd_type -->.
- **Additional gadget functions in scripts:** `ffs.adb` (Android Debug Bridge via FunctionFS), `rndis` (USB Ethernet), `uac1` / `uac2` (USB Audio), and `uvc` (USB Video) <!-- cite: results/usb_hid.toml#gadget_functions -->.
- **Bundled KVMD HID plugins:** `bt`, `ch9329`, `otg`, `serial`, `spi` (only `otg` is active in the default configuration) <!-- cite: results/usb_hid.toml#hid_plugins, results/usb_hid.toml#hid_type -->.

---

## Keymaps

The firmware ships 35 keyboard layouts for translating web client symbols to USB HID scan codes <!-- cite: results/usb_hid.toml#keymap_count, results/usb_hid.toml#keymaps -->:

`ar`, `bepo`, `cz`, `da`, `de`, `de-ch`, `en-gb`, `en-us`, `en-us-altgr-intl`, `es`, `et`, `fi`, `fo`, `fr`, `fr-be`, `fr-ca`, `fr-ch`, `hr`, `hu`, `is`, `it`, `ja`, `lt`, `lv`, `mk`, `nl`, `no`, `pl`, `pt`, `pt-br`, `ru`, `sl`, `sv`, `th`, `tr`.

---

## Clean-Room & Host Compatibility Notes

- **BIOS/UEFI compatibility:** Exposing `keyboard_boot` (`protocol=1, subclass=1`) on `/dev/hidg0` and `mouse_relative` (`protocol=2, subclass=1`) on `/dev/hidg2` ensures pre-OS firmware menus work even when hosts ignore non-boot absolute mouse descriptors <!-- cite: results/usb_hid.toml#primary_keyboard_device, results/usb_hid.toml#mouse_alt_device, results/usb_hid.toml#descriptors -->.
- **Static default serial:** The default `CAFEBABE` serial string is hardcoded in KVMD defaults; clean-room builds connecting multiple devices to the same host should assign unique per-device serial numbers in configfs <!-- cite: results/usb_hid.toml#serial -->.
- **Clean-room DIY reconstruction:** Any standard mainline Linux kernel with `CONFIG_USB_CONFIGFS`, `CONFIG_USB_CONFIGFS_F_HID`, and `CONFIG_USB_CONFIGFS_MASS_STORAGE` can expose identical HID descriptors and device nodes without proprietary blobs.

---

## Verification

Reproduce all findings in this document:

```bash
nix develop --command uv run python3 scripts/analyze_usb_hid.py --write
```
