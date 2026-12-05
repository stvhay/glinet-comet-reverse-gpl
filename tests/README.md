# Testing

Automated test suite for Python analysis scripts, shared libraries, code quality, and traceability enforcement.

## Running Tests

Run inside the reproducible Nix environment using `uv run`:

```bash
nix develop

# Full CI parity check (pytest + cov >=60%, ruff, shellcheck, mypy, strict traceability)
./scripts/quality-check.sh

# Run all tests
uv run pytest

# Run specific test file
uv run pytest tests/test_analyze_rkfw.py -v

# Run with coverage report
uv run pytest tests/ --cov=scripts --cov-report=term --cov-fail-under=60

# Skip slow tests
uv run pytest -m "not slow"
```

## Test Structure

- `tests/conftest.py` — Adds repository root and `scripts/` to `sys.path` automatically (do **not** add `sys.path.insert` inside individual test files).
- `tests/_pyc_helpers.py` — Shared synthetic CPython 3.12 marshal v4 `.pyc` fixture builder so bytecode tests run cleanly on Python 3.11–3.14 without firmware binaries.
- `tests/test_code_quality.py` — Runs `ruff format --check`, `ruff check`, and `shellcheck` across `scripts/**/*.sh`.
- `tests/test_verify_traceability.py` — Tests citation parsing, TOML field validation, freshness comparison, and `--strict` uncited-fact checks.
- `tests/test_analyze_*.py`, `tests/test_lib_*.py`, `tests/test_*.py` — Unit and CLI tests for each analysis script and shared library using mocked/synthetic fixtures (no firmware downloads required in CI).

## Coverage & CI

- **CI minimum gate:** `60%` (`--cov-fail-under=60` in `.github/workflows/ci.yml`).
- **Stretch target for new modules:** `>=80%` statement coverage.
- CI runs on every push to `main` and every pull request via `.github/workflows/ci.yml` (`check`, `test`, `analyze`, `traceability`).
