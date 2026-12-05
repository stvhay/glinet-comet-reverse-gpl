## Summary

<!-- What does this PR do? 1-3 bullet points. -->

## Issue

<!-- Link to the GitHub issue this addresses. -->

Closes #

## Verification

<!-- Paste command verification summary (e.g., ./scripts/quality-check.sh output). -->

## Checklist

- [ ] Linked to a GitHub issue (`Closes #...`)
- [ ] `./scripts/quality-check.sh` passes (`uv run pytest --cov=scripts --cov-fail-under=60`, `ruff`, `shellcheck`, `mypy scripts/`, `verify_traceability.py --strict`)
- [ ] Conventional commit messages used (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`) and linear history preserved (rebase-merge)
- [ ] No binary files (`*.bin`, `*.img`) or credentials committed
- [ ] New analysis scripts write deterministic `results/*.toml` with source/method metadata
- [ ] Documentation / wiki updated and strictly cited (if applicable)
