# CLAUDE.md

Claude Code–specific guidance for this repository. See **[AGENTS.md](AGENTS.md)** for the canonical, tool-agnostic repository contract (methodology, commands, CI/traceability gates, directory layout, `diy/kernel/` `GPL-2.0-only` exception, and Git/PR rules).

## Quick Verification

```bash
# Enter Nix environment (or run `direnv allow`)
nix develop

# Full CI parity check (pytest + cov >=60%, ruff, shellcheck, mypy, strict traceability)
./scripts/quality-check.sh
```

> Note: `uv run pytest` alone runs unit tests, `ruff`, and `shellcheck`, but does **not** run `mypy scripts/`, `--cov-fail-under=60`, or `verify_traceability.py --strict`. Always run `./scripts/quality-check.sh` before committing.

## Firmware & Rockchip SDK Reference

- **URL:** `https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2-1128-1764344791.img`
- **Format:** Rockchip `RKFW` / `RKAF` firmware image (SoC: Rockchip RV1126, ARMv7)
- **Relevant GL.iNet repos:** `gl-inet/glkvm-opensdk-rv1126`, `gl-inet/kernel-4.19` (4.19.111), `gl-inet/buildroot-2018` (2018.02-rc3)
- **Not RM1:** `kernel-6.1` and `buildroot-2024` target newer models (RM1PE/RM10/RM10RC), not the original RM1.

## Documentation & Traceability

- Hand-written docs (`README.md`, `docs/analysis/*.md`, `docs/diy/*.md`, `wiki/*.md`) cite `results/*.toml` via `<!-- cite: results/<file>.toml#<field> -->` and are enforced by `verify_traceability.py --strict`.
- Dynamic wiki pages (`templates/wiki/*.md.j2` → `wiki/*.md`) use read-only `load_results('<name>')` + `| src` and render via `./scripts/render_wiki.sh`.

## Containerized Workloads (Optional)

Docker/Podman access is **opt-in and disabled by default**. When isolated environments or vendor SDK replication are needed:
- Enter `nix develop .#docker` (adds `docker-client` without requiring a local daemon)
- Copy `containers/docker-config.toml.example` to `.claude/docker-config.toml` (gitignored; never commit daemon URLs or credentials)
- Run containers through `scripts/container_run.py` (enforces non-root `--user 1000:1000`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--read-only`, `--tmpfs`, and `--network=none`)
- Follow [`docs/docker-security.md`](docs/docker-security.md)

## Claude Code Subagents

Project-specific agents live in `.claude/agents/`:

| Agent | Model | Use for |
|-------|-------|---------|
| `code-reviewer` | Opus | Thorough code review after significant changes |
| `quick-task` | Haiku | Typos, simple edits, basic commands |

## Optional Plugins

Claude Code sessions may optionally use workflow plugins from `github:stvhay/my-claude-plugins` (`dev-workflow-toolkit`, `thinking-toolkit`, `writing-toolkit`, `multi-agent-toolkit`, `skill-creator`, `stamp`, `ux-toolkit`, `redteam`). They are optional accelerators and never required for contributors or non-Claude agents.

## Git & Permissions

- Use atomic conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`); add `Co-Authored-By: Claude <noreply@anthropic.com>` during Claude sessions.
- Never push without explicit user permission. Pre-push hook runs pytest automatically.
- Branch off `main`, open a PR, wait for CI (`check`, `test`, `analyze`, `traceability`), and rebase-merge (`main` enforces linear history).
