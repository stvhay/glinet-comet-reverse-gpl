#!/usr/bin/env bash
# Run all quality checks that CI runs (pytest + coverage, ruff, shellcheck, mypy, traceability).
# Use this before committing to catch issues early.

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "🔍 Running full CI quality checks..."
echo ""

# Change to repo root
cd "$(git rev-parse --show-toplevel)"

# Check if we're in nix develop shell
if [[ -z "${IN_NIX_SHELL:-}" ]]; then
    echo -e "${YELLOW}⚠️  Not in nix shell, entering nix develop...${NC}"
    exec nix develop --command bash "$0" "$@"
fi

run_step() {
    local label="$1"
    shift
    echo "▶ $label"
    if ! "$@"; then
        echo ""
        echo -e "${RED}❌ Failed: $label${NC}"
        echo ""
        echo "Quick fixes:"
        echo "  - Fix linting:    ruff check --fix scripts/ tests/"
        echo "  - Fix formatting: ruff format scripts/ tests/"
        echo "  - Type checks:    mypy scripts/"
        echo "  - Traceability:   uv run python3 scripts/verify_traceability.py --docs-dir docs --wiki-dir wiki --files README.md --results-dir results --strict"
        exit 1
    fi
}

run_step "pytest + ruff + shellcheck + coverage (>=60%)" \
    uv run pytest tests/ -q --cov=scripts --cov-fail-under=60

run_step "mypy scripts/" \
    mypy scripts/

run_step "strict traceability verification" \
    uv run python3 scripts/verify_traceability.py \
        --docs-dir docs \
        --wiki-dir wiki \
        --files README.md \
        --results-dir results \
        --strict

echo ""
echo -e "${GREEN}✅✅✅ All CI quality checks passed! ✅✅✅${NC}"
echo ""
echo "Safe to commit and push."
