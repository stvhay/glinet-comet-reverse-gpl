# AGENTS.md

Canonical instructions for all AI coding agents (Claude Code, Antigravity, Codex, etc.) working on this repository.

## Agent Quick-Start

1. **Environment:** Run all commands inside `nix develop` (or `direnv allow`). Nix provides system tools (`binwalk`, `dtc`, `ruff`, `mypy`, `shellcheck`, `uv`, `picocom`, `rkdeveloptool`, `sigrok-cli`); `uv` manages Python packages (`pyproject.toml` + `uv.lock`).
2. **Always prefix Python/pytest with `uv run`:** Bare `pytest` or `python3 scripts/...` fails outside `uv`'s virtualenv.
3. **Full local CI gate (run before committing):**
   ```bash
   ./scripts/quality-check.sh
   ```
   This runs `uv run pytest --cov=scripts --cov-fail-under=60` (includes `ruff` + `shellcheck`), `mypy scripts/`, and `verify_traceability.py --strict`.
4. **Analysis scripts:** `./scripts/analyze.sh` runs the 8 core firmware modules (`binwalk`, `device-trees`, `uboot`, `rootfs`, `boot-process`, `network-services`, `proprietary-blobs`, `secure-boot`). Standalone analyzers (`analyze_rkfw.py`, `analyze_usb_hid.py`, `analyze_web_api.py`, `analyze_atx_control.py`, `analyze_kernel_upstream.py`, `analyze_buildroot_upstream.py`, `analyze_kernel_drivers.py`, `analyze_ustreamer.py`, `reconstruct_build_config.py`, `monitor_releases.py`, `compliance_ledger.py`) run individually with `--write`.
5. **Traceability rule:** Every hex offset (`0x...`), version string (`X.Y.Z`), 40–64 char SHA hash, or system path (`/usr/...`, `/etc/...`, `/dev/...`, `/proc/...`, `/sys/...`) outside fenced code blocks in `docs/`, `wiki/`, or `README.md` MUST have a `<!-- cite: results/<file>.toml#<field> -->` citation.
6. **Tests (`tests/conftest.py`):** Repo root and `scripts/` are already on `sys.path` via `tests/conftest.py` — do **not** add `sys.path.insert` to test files.
7. **Git / PR policy:** Branch off `main`, use atomic conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`), open a PR, wait for CI (`check`, `test`, `analyze`, `traceability`), and merge via **rebase-and-merge** (`main` enforces linear history). Never push directly to `main`.

---

## Project & Methodology

**Black-box reverse engineering** of the GL.iNet Comet (GL-RM1) KVM device to audit GPL/LGPL compliance and document clean-room hardware/software interfaces.

**Critical Methodology — All findings must derive from scripts. No magic numbers. Replicable methodology only.**

- Scripts are the source of truth; every offset, address, version, or value must trace to committed script output in `results/*.toml`.
- Anyone running our scripts on the public firmware image must arrive at identical conclusions.
- If you discover something manually, encode the extraction into a script first before documenting it.

### License Exception

- Default license for scripts and docs: **AGPL-3.0 with Military Use Restrictions** (`LICENSE.md` + `LICENSE.ADDENDUM.md`).
- Exception: **`diy/kernel/` is `GPL-2.0-only`** for Linux kernel compatibility (do not mix AGPL code into `diy/kernel/`).

## Completed Staff Work

Apply **Completed Staff Work** when reporting to the user or making recommendations:
- Present finished solutions, not open-ended problems.
- Work out technical details and verification yourself.
- Deliver tested, CI-verified changes ready for approval.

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

## Documentation & Traceability

Analysis scripts output deterministic TOML cached in `results/*.toml`. Two documentation formats are supported and both are verified by `scripts/verify_traceability.py --strict`:

1. **Hand-written Markdown (`README.md`, `docs/analysis/*.md`, `docs/diy/*.md`, `wiki/*.md`):**
   Attach inline HTML citations referencing valid TOML fields:
   ```markdown
   Vendor ID `0x38eb` <!-- cite: results/usb_hid.toml#vendor_id_hex -->
   ```
   Directories skipped by the verifier (`SKIP_SUBDIRS`): `plans`, `reviews`, `archive`, `quality`, `reports`.
2. **Jinja Wiki Templates (`templates/wiki/*.md.j2` → `wiki/*.md`):**
   Use read-only `load_results('<name>')` and the `| src` filter (which reads `<field>_source` / `<field>_method` keys and emits footnotes via `{{ render_footnotes() }}`):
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

## Code Style & Testing

- **Bash:** `set -euo pipefail`, quote variables, pass `shellcheck`.
- **Python:** Type hints for public APIs (`mypy scripts/` strict mode), `ruff check` + `ruff format` (100-char line length), PEP 8.
- **Bytecode analysis:** Use `scripts/lib/pyc_reader.py` for CPython 3.12 `.pyc` files so host Python 3.11–3.14 never re-packs `co_code`.
- **Containers:** Use `scripts/container_run.py` + `docs/docker-security.md` (opt-in only, non-root, `--cap-drop=ALL`, `--read-only`, `--network=none`).

## Quality Management

ISO 9001:2015-aligned governance docs live in `docs/quality/` (`PROCEDURES.md`, `COMPETENCY-MATRIX.md`, `QUALITY-POLICY.md`) as reference documentation; day-to-day agent rules are captured in this file.

## Boundaries

### Always
- Run commands inside `nix develop` using `uv run` for Python/pytest
- Run `./scripts/quality-check.sh` before committing
- Use atomic conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`)
- Use issue templates (`analysis`, `bug`, `chore`, `documentation`, `ideation`, `infrastructure`)

### Ask First
- Before pushing to remote (unless authorized for the current task)
- Before modifying CI workflows (`.github/workflows/*`)
- Before adding new dependencies to `flake.nix` or `pyproject.toml`

### Never
- Commit binary files (`*.bin`, `*.img`, `*.squashfs`), extracted firmware, or proprietary data
- Commit `.claude/docker-config.toml`, `config.env`, or credentials
- Use undocumented magic numbers or claims that cannot be reproduced by scripts
- Push directly to `main` (use PR + rebase-merge)
