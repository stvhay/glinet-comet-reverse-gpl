# Usage Guide

How to run the reproducible analysis, compliance monitoring, and verification tools in this repository.

## Quick Start

Install [Nix](https://nixos.org/download.html) with flakes enabled (optional: `direnv allow`), then run:

```bash
nix develop

# Run core 8-module firmware analysis pipeline (downloads firmware automatically)
./scripts/analyze.sh

# Run full local CI quality gate (pytest + coverage >=60%, ruff, shellcheck, mypy, strict traceability)
./scripts/quality-check.sh
```

## Standalone Analyzers

Specialized analyzers cache deterministic TOML results directly into `results/`:

```bash
uv run python3 scripts/analyze_rkfw.py --write              # RKFW/RKAF container & MD5
uv run python3 scripts/analyze_usb_hid.py --write           # USB OTG HID descriptors
uv run python3 scripts/analyze_web_api.py --write           # KVMD HTTP/WS API & auth
uv run python3 scripts/analyze_atx_control.py --write       # ATX serial MCU & Fingerbot
uv run python3 scripts/reconstruct_build_config.py --write  # Build config & gaps
uv run python3 scripts/monitor_releases.py --write          # Firmware release monitor
uv run python3 scripts/compliance_ledger.py --sync-releases --write
```

## Optional Containerized Execution

For isolated extraction or vendor SDK builds, opt into the Docker client shell (`docs/docker-security.md`):

```bash
nix develop .#docker
cp containers/docker-config.toml.example .claude/docker-config.toml
uv run python3 scripts/container_run.py --check
```

## Extract from a Physical Device

If you own a Comet, you can dump partitions over SSH (read-only) or capture UART boot logs:

```bash
cp config.env.template config.env
# Edit config.env with device IP and password
./scripts/extract-partitions.sh

# Capture 1500000-baud UART boot log and parse into TOML
./scripts/hardware/capture_boot_log.sh --device /dev/ttyUSB0 --output output/boot.log
uv run python3 scripts/hardware/analyze_boot_log.py output/boot.log --write
```

## Project Structure

| Directory | Contents |
|-----------|----------|
| `scripts/` | Core, standalone, Ghidra, and hardware analysis scripts |
| `results/` | Committed deterministic TOML caches backing documentation |
| `docs/analysis/` | Cited firmware analysis, protocol, and feasibility reports |
| `docs/diy/` & `diy/` | Clean-room driver specs, DTSI parity overlay, and kernel code |
| `templates/wiki/` & `wiki/` | Jinja wiki templates and rendered GitHub Wiki pages |
| `containers/` | Hardened non-root Dockerfiles and config template |
| `tests/` | Automated unit, quality, and traceability test suite |
| `downloads/` & `output/` | Local cached firmware and scratch outputs (gitignored) |

## Resources

- [GL.iNet Forum Discussion](https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955)
- [GL.iNet OpenSDK (`gl-inet/glkvm-opensdk-rv1126`)](https://github.com/gl-inet/glkvm-opensdk-rv1126)
- [GL.iNet Kernel (`gl-inet/kernel-4.19`)](https://github.com/gl-inet/kernel-4.19)
- [GL.iNet Buildroot (`gl-inet/buildroot-2018`)](https://github.com/gl-inet/buildroot-2018)
- [Rockchip Open Source](https://opensource.rock-chips.com/)
- [GPL v2 License Text](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html)
