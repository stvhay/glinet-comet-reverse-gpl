# Agent Reference (`glinet-comet-reversing`)

Detailed command catalog, traceability citation syntax, Jinja wiki guide, repository layout, code style, and container/QMS pointers extracted from `AGENTS.md` for on-demand reading. Start from [../AGENTS.md](../AGENTS.md) for quick-start gates and non-negotiable boundaries.

## Common Commands

```bash
# Enter development environment (required for all commands)
nix develop

# Optional Docker client shell (opt-in; requires gitignored .claude/docker-config.toml)
nix develop .#docker

# Full local CI parity check (pytest + cov >=60%, ruff, shellcheck, mypy, strict traceability)
./scripts/quality-check.sh

# Individual quality commands
uv run pytest tests/ -q --cov=scripts --cov-fail-under=60
ruff check scripts/ tests/
ruff format --check scripts/ tests/
mypy scripts/
shellcheck scripts/*.sh scripts/lib/*.sh scripts/ghidra/*.sh scripts/hardware/*.sh
uv run python3 scripts/verify_traceability.py \
  --docs-dir docs --wiki-dir wiki --files README.md --results-dir results --strict

# Core 8-module analysis pipeline
./scripts/analyze.sh

# Render Jinja wiki templates (templates/wiki/*.md.j2 -> wiki/*.md)
./scripts/render_wiki.sh
```

## Analysis Scripts

- **Core 8 modules (`./scripts/analyze.sh`):** `binwalk`, `device-trees`, `uboot`, `rootfs`, `boot-process`, `network-services`, `proprietary-blobs`, `secure-boot`.
- **Standalone analyzers (run individually with `--write`):** `analyze_rkfw.py`, `analyze_usb_hid.py`, `analyze_web_api.py`, `analyze_atx_control.py`, `analyze_kernel_upstream.py`, `analyze_buildroot_upstream.py`, `analyze_kernel_drivers.py`, `analyze_ustreamer.py`, `reconstruct_build_config.py`, `monitor_releases.py`, `compliance_ledger.py`.

## Documentation & Traceability

Analysis scripts output deterministic TOML cached in `results/*.toml`. Both documentation formats are verified by `scripts/verify_traceability.py --strict`:

1. **Hand-written Markdown (`README.md`, `docs/analysis/*.md`, `docs/diy/*.md`, `wiki/*.md`):**
   Every hex offset (`0x...`), version string (`X.Y.Z`), 40–64 char SHA hash, or system path (`/usr/...`, `/etc/...`, `/dev/...`, `/proc/...`, `/sys/...`) outside fenced code blocks MUST attach an inline HTML citation referencing a valid TOML field:
   ```markdown
   Vendor ID `0x38eb` <!-- cite: results/usb_hid.toml#vendor_id_hex -->
   ```
   Directories skipped by the verifier (`SKIP_SUBDIRS`): `plans`, `reviews`, `archive`, `quality`, `reports`.
2. **Jinja Wiki Templates (`templates/wiki/*.md.j2` → `wiki/*.md`):**
   Use read-only `load_results('<name>')` and the `| src` filter (reads `<field>_source` / `<field>_method` keys and emits footnotes via `{{ render_footnotes() }}`):
   ```jinja
   {% set fw = load_results('firmware_releases') %}
   Latest release: v{{ fw.latest_version | src }}

   {{ render_footnotes() }}
   ```
   *(Never wrap `| src` inside backticks — Markdown footnotes do not parse inside inline code.)*

## Repository Structure

```text
scripts/              # Core (analyze.sh) and standalone (analyze_*.py) analyzers
  lib/                # Shared libs: base_script.py, output.py, pyc_reader.py (Py3.12 marshal v4),
                      #   firmware.py, finders.py, extraction.py, devicetree.py, offsets.py
  hardware/           # Serial UART capture (capture_boot_log.sh, analyze_boot_log.py) & sigrok SPI
  ghidra/             # Headless Ghidra decompilation scripts
results/              # Committed deterministic TOML analysis caches
docs/                 # Analysis reports (docs/analysis/), DIY specs (docs/diy/), references, QMS
templates/wiki/       # Jinja2 templates rendered to wiki/ via ./scripts/render_wiki.sh
wiki/                 # GitHub Wiki pages (synced via .github/workflows/sync-wiki.yml)
diy/                  # Clean-room DIY kernel drivers & DTSI parity overlay (diy/kernel/ = GPL-2.0-only)
containers/           # Hardened non-root Dockerfiles & docker-config.toml.example
tests/                # pytest suite (tests/conftest.py configures sys.path; test_code_quality.py)
output/, downloads/   # Local scratch & firmware cache (gitignored — never commit)
```

## Code Style, Bytecode & Containers

- **Bash:** `set -euo pipefail`, quote variables, pass `shellcheck`.
- **Python:** Type hints for public APIs (`mypy scripts/` strict mode), `ruff check` + `ruff format` (100-char line length), PEP 8.
- **Tests:** Repo root and `scripts/` are on `sys.path` via `tests/conftest.py` — do not add `sys.path.insert` to test files.
- **Bytecode analysis:** Use `scripts/lib/pyc_reader.py` for CPython 3.12 `.pyc` files so host Python 3.11–3.14 never re-packs `co_code`.
- **Containers (opt-in only):** Enter `nix develop .#docker`, copy `containers/docker-config.toml.example` to gitignored `.claude/docker-config.toml`, and invoke `scripts/container_run.py` (enforces non-root `--user 1000:1000`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--read-only`, `--tmpfs`, `--network=none`). See [docs/docker-security.md](../docker-security.md).

## Quality Management

ISO 9001:2015-aligned governance docs live in `docs/quality/` (`PROCEDURES.md`, `COMPETENCY-MATRIX.md`, `QUALITY-POLICY.md`) as reference documentation; day-to-day agent rules live in `AGENTS.md`.

## Firmware & Rockchip SDK Reference

- **URL:** `https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2-1128-1764344791.img`
- **Format:** Rockchip `RKFW` / `RKAF` firmware image (SoC: Rockchip RV1126, ARMv7)
- **Relevant GL.iNet repos:** `gl-inet/glkvm-opensdk-rv1126`, `gl-inet/kernel-4.19` (4.19.111), `gl-inet/buildroot-2018` (2018.02-rc3)
- **Not RM1:** `kernel-6.1` and `buildroot-2024` target newer models (RM1PE/RM10/RM10RC), not the original RM1.
