# ATX Power Control Board & Fingerbot Analysis

[← Analysis Reports](SUMMARY.md)

---

Static analysis of how the GL.iNet Comet (GL-RM1) controls target host ATX power and reset lines, plus its companion BLE Fingerbot dongle integration.

**Firmware:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/binwalk.toml#firmware_file -->
**Source:** [scripts/analyze_atx_control.py](../../scripts/analyze_atx_control.py) → [results/atx_control.toml](../../results/atx_control.toml)

---

## Summary of Findings

| Question | Finding |
|----------|---------|
| **Communication bus** | USB CDC-ACM serial device (`/dev/ttyACM0`) to a dedicated external MCU — **not** raw SoC GPIO <!-- cite: results/atx_control.toml#serial_device --> |
| **KVMD plugin** | Custom `glatx` plugin invoking the 6,153-byte Bash helper `/usr/sbin/atxpower` <!-- cite: results/atx_control.toml#kvmd_atx_plugin_type, results/atx_control.toml#helper_script, results/atx_control.toml#helper_script_size --> |
| **Wire protocol** | Line-oriented ASCII commands (6 commands) with `RCV: <CMD>` acknowledgements and `1s` UART wait timeout <!-- cite: results/atx_control.toml#wire_command_count, results/atx_control.toml#uart_timeout, results/atx_control.toml#wire_commands --> |
| **Power / HDD LED** | Power LED state is read (`0=off`, `1=on`, `2=sleep`); **HDD LED sensing is not supported** (`hdd_led_supported = false`) <!-- cite: results/atx_control.toml#power_state_codes, results/atx_control.toml#hdd_led_supported --> |
| **Button simulation** | Short power press (`POWER_SW`), 6,500 ms force-off hold (`POWER_SW_FORCE 6500`), and reset (`POWER_RESET`) <!-- cite: results/atx_control.toml#force_power_hold_ms, results/atx_control.toml#wire_commands --> |
| **Separate MCU?** | Yes — includes a serial number query (`GET_SN`) and MCU bootloader entry command (`UPDATE`) <!-- cite: results/atx_control.toml#wire_commands --> |

---

## ATX Hardware & Software Architecture

In `/etc/kvmd/main.yaml`, KVMD configures `atx.type = "glatx"` instead of PiKVM's standard `gpio` ATX plugin <!-- cite: results/atx_control.toml#kvmd_atx_plugin_type -->. Rather than toggling RV1126 GPIO pins directly, `kvmd/plugins/atx/glatx.pyc` delegates hardware I/O to the shell script `/usr/sbin/atxpower` (6,153 bytes), which communicates with an external USB-attached microcontroller over `/dev/ttyACM0` <!-- cite: results/atx_control.toml#helper_script, results/atx_control.toml#helper_script_size, results/atx_control.toml#serial_device -->.

Serial port setup in `/usr/sbin/atxpower`:
- **Device:** `/dev/ttyACM0` <!-- cite: results/atx_control.toml#serial_device -->
- **TTY flags:** `stty -F <dev> -echo` (disables local echo so responses do not collide with transmitted commands) <!-- cite: results/atx_control.toml#stty_flags -->
- **Response timeout:** `1s` (`UART_WAIT_TIME`) <!-- cite: results/atx_control.toml#uart_timeout -->

---

## ASCII Serial Wire Protocol

`/usr/sbin/atxpower` sends newline-terminated ASCII commands over `/dev/ttyACM0` and validates an explicit `RCV: <COMMAND>` acknowledgement prefix from the ATX MCU <!-- cite: results/atx_control.toml#serial_device, results/atx_control.toml#wire_commands -->:

| CLI Action | TX Command | Expected MCU Ack | Behavior / Response Payload |
|------------|------------|------------------|-----------------------------|
| `power_state` | `GET_POWER_STATE` | `RCV: GET_POWER_STATE` | Returns numeric power state code (`0`, `1`, or `2`) <!-- cite: results/atx_control.toml#wire_commands, results/atx_control.toml#power_state_codes --> |
| `click_power_short` | `POWER_SW` | `RCV: POWER_SW` | Momentary power button closure <!-- cite: results/atx_control.toml#wire_commands --> |
| `click_power_long` | `POWER_SW_FORCE 6500` | `RCV: POWER_SW_FORCE` | Holds power button closed for `6500` ms (force power-off) <!-- cite: results/atx_control.toml#force_power_hold_ms, results/atx_control.toml#wire_commands --> |
| `click_reset` | `POWER_RESET` | `RCV: POWER_RESET` | Momentary reset button closure <!-- cite: results/atx_control.toml#wire_commands --> |
| `get_sn` | `GET_SN` | `RCV: GET_SN` | Returns alphanumeric ATX board serial number <!-- cite: results/atx_control.toml#wire_commands --> |
| `boot` | `UPDATE` | `RCV: UPDATE` | Switches the ATX MCU into firmware bootloader/update mode <!-- cite: results/atx_control.toml#wire_commands --> |

### Power State Codes

`GET_POWER_STATE` maps the target motherboard power LED / rail state to 3 discrete values <!-- cite: results/atx_control.toml#power_state_codes -->:

| Code | Meaning |
|------|---------|
| `0` | Host powered off |
| `1` | Host powered on |
| `2` | Host in sleep / suspend (blinking power LED) |

### HDD LED Support

Static inspection of `kvmd/plugins/atx/glatx.pyc` confirms HDD activity LED reporting is **not implemented** (`hdd_led_supported = false`); the plugin reports `hdd = False` unconditionally <!-- cite: results/atx_control.toml#hdd_led_supported -->.

### Helper Script CLI Actions

The helper script exposes 10 high-level CLI subcommands consumed by `glatx.pyc` and administrators <!-- cite: results/atx_control.toml#cli_command_count, results/atx_control.toml#cli_commands -->:

- **Idempotent power control (checks `GET_POWER_STATE` before pulsing):** `power_on`, `power_off`, `power_off_hard`, `power_reset`
- **Direct button pulses:** `click_power_short`, `click_power_long`, `click_reset`
- **Diagnostics & maintenance:** `power_state`, `get_sn`, `boot`

---

## DIY ATX Control Board Compatibility

Because the protocol is plain-text ASCII over standard USB CDC-ACM (`/dev/ttyACM0`) with no cryptographic authentication or proprietary binary framing, a clean-room DIY ATX board is straightforward to build <!-- cite: results/atx_control.toml#serial_device, results/atx_control.toml#wire_commands -->:

- **Microcontroller:** Any USB CDC-ACM capable MCU (e.g., RP2040, STM32F1/F0, ATmega32U4, ESP32-S2/S3) exposing a single virtual serial port.
- **Isolation:** Two optocouplers (e.g., PC817 / TLP281) across motherboard `PWR_SW` and `RST_SW` headers, plus one optocoupler or voltage-divider input sensing `PWR_LED` (measuring steady-low, steady-high, and blink cadence for states `0`, `1`, `2`).
- **Firmware behavior:** Parse newline-terminated ASCII commands (`GET_POWER_STATE`, `POWER_SW`, `POWER_SW_FORCE <ms>`, `POWER_RESET`, `GET_SN`), immediately echo `RCV: <CMD>`, perform the pulse or measurement, and print the status digit (`0`/`1`/`2`) or serial string within the `1s` timeout <!-- cite: results/atx_control.toml#uart_timeout, results/atx_control.toml#wire_commands, results/atx_control.toml#power_state_codes -->.

---

## Companion Hardware: GL.iNet Fingerbot BLE Dongle

Alongside the wired ATX board, the Comet firmware includes built-in support for GL.iNet's wireless Fingerbot mechanical button pusher via a USB BLE dongle:

| Property | Value |
|----------|-------|
| **USB VID:PID** | `0x2fe3` : `0x000b` <!-- cite: results/atx_control.toml#fingerbot_usb_vid, results/atx_control.toml#fingerbot_usb_pid --> |
| **USB Product Name** | `FGB01-Dongle` <!-- cite: results/atx_control.toml#fingerbot_product_name --> |
| **udev Auto-Run Rule** | `/etc/udev/rules.d/99-usb-auto-run.rules` <!-- cite: results/atx_control.toml#fingerbot_udev_rule --> |
| **Init Script** | `/etc/init.d/S99_fgb_init` <!-- cite: results/atx_control.toml#fingerbot_init_script --> |
| **CLI Binary** | `/usr/sbin/fingerbot` <!-- cite: results/atx_control.toml#fingerbot_cli_binary --> |
| **KVMD API Routes** | `/fingerbot/battery`, `/fingerbot/click`, `/fingerbot/exist`, `/fingerbot/local_version`, `/fingerbot/pull`, `/fingerbot/push`, `/fingerbot/upgrade`, `/fingerbot/upload` <!-- cite: results/atx_control.toml#fingerbot_api_paths --> |

---

## Verification

Reproduce all findings in this document:

```bash
nix develop --command uv run python3 scripts/analyze_atx_control.py --write
```
