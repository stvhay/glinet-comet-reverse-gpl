# AGENTS.md

Canonical instructions for AI agents working on **black-box reverse engineering** of the GL.iNet Comet (GL-RM1) KVM device to audit GPL/LGPL compliance and document clean-room hardware/software interfaces. Full command list, analyzer inventory, citation syntax, repo tree, and container guide live in [docs/quality/AGENT_REFERENCE.md](docs/quality/AGENT_REFERENCE.md).

## Quick-Start & CI Gate

1. **Environment:** Run all commands inside `nix develop` (or `direnv allow`). Always prefix Python/pytest with `uv run` (bare `pytest`/`python3` fails outside `uv`'s venv).
2. **Full local CI gate (run before committing):**
   ```bash
   ./scripts/quality-check.sh
   ```
   Runs `uv run pytest --cov=scripts --cov-fail-under=60` (incl. `ruff` + `shellcheck`), `mypy scripts/`, and `verify_traceability.py --strict`. (`uv run pytest` alone skips `mypy`, coverage threshold, and traceability.)
3. **Analysis & wiki:** `./scripts/analyze.sh` runs the 8 core modules; `./scripts/render_wiki.sh` renders `templates/wiki/*.md.j2` → `wiki/*.md`.
4. **Tests:** `tests/conftest.py` puts repo root and `scripts/` on `sys.path` — do **not** add `sys.path.insert` to test files.

## Methodology, Traceability & Licensing

- **Scripts are the source of truth:** No magic numbers. Every offset, address, version, or value must trace to committed script output in `results/*.toml`. Encode manual discoveries in a script before documenting them.
- **Strict traceability:** Every hex offset (`0x...`), version (`X.Y.Z`), 40–64 char SHA hash, or system path (`/usr/`, `/etc/`, `/dev/`, `/proc/`, `/sys/`) outside fenced code blocks in `docs/`, `wiki/`, or `README.md` MUST carry `<!-- cite: results/<file>.toml#<field> -->` (details in [docs/quality/AGENT_REFERENCE.md](docs/quality/AGENT_REFERENCE.md)).
- **License exception:** Default license is **AGPL-3.0 with Military Use Restrictions** (`LICENSE.md` + `LICENSE.ADDENDUM.md`). **`diy/kernel/` is `GPL-2.0-only`** — never mix AGPL code into `diy/kernel/`.
- **Containers (opt-in):** Use `nix develop .#docker` + `scripts/container_run.py` per [docs/docker-security.md](docs/docker-security.md).

## Git / PR Policy & Boundaries

- **PR-only `main`:** Branch off `main`, use atomic Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`), open a PR, wait for CI (`check`, `test`, `analyze`, `traceability`), and **rebase-and-merge** (linear history). Never push directly to `main`.
- **Ask first:** Pushing to remote (unless authorized for the task), modifying `.github/workflows/*`, or adding dependencies to `flake.nix` / `pyproject.toml`.
- **Never:** Commit binaries (`*.bin`, `*.img`, `*.squashfs`), extracted firmware, `.claude/docker-config.toml`, `config.env`, credentials, or unscripted magic numbers.
- Report completed, CI-verified changes rather than open-ended problems.
