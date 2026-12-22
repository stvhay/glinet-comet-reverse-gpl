# Contributing with AI Coding Agents

This guide covers using AI coding agents (Claude Code, Antigravity, Codex, etc.) to contribute to this repository.

For general contribution guidelines, see [CONTRIBUTING.md](https://github.com/stvhay/glinet-comet-reverse-gpl/blob/main/CONTRIBUTING.md) and the canonical agent contract in [AGENTS.md](https://github.com/stvhay/glinet-comet-reverse-gpl/blob/main/AGENTS.md).

## Quick Setup

```bash
git clone https://github.com/stvhay/glinet-comet-reverse-gpl.git
cd glinet-comet-reverse-gpl

# Enter the reproducible Nix dev environment (or run `direnv allow`)
nix develop

# Verify full CI quality suite locally (pytest + cov >=60%, ruff, shellcheck, mypy, traceability)
./scripts/quality-check.sh
```

## How Agents Orient in This Repository

- **`AGENTS.md`** is the tool-agnostic repository contract: black-box methodology, commands (`nix develop`, `uv run`, `./scripts/quality-check.sh`), traceability citation rules (`<!-- cite: results/<file>.toml#<field> -->`), directory structure, `diy/kernel/` `GPL-2.0-only` license exception, and Git/PR linear-history policy.
- **`CLAUDE.md`** shims directly to `AGENTS.md` (`@AGENTS.md`).
- **`docs/quality/AGENT_REFERENCE.md`** provides the extended command catalog, analyzer inventory, citation syntax, firmware reference, and container notes on demand.
- **`results/*.toml`** caches structured analysis outputs from every script. Point agents directly at relevant TOML caches rather than pasting prose summaries.
- **Strict traceability CI** validates every hex offset, version string, SHA hash, and system path outside fenced code blocks via `uv run python3 scripts/verify_traceability.py --docs-dir docs --wiki-dir wiki --files README.md --results-dir results --strict`.
