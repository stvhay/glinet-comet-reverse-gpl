#!/usr/bin/env python3
"""Update GitHub gist with scratchpad status or GPL compliance monitoring dashboard.

Usage:
    # Legacy scratchpad mode (default)
    uv run python3 scripts/update-status-gist.py

    # Compliance monitoring dashboard mode
    uv run python3 scripts/update-status-gist.py --compliance --dry-run
    uv run python3 scripts/update-status-gist.py --compliance --gist-id <ID>
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

sys.path.insert(0, str(Path(__file__).parent))

from compliance_ledger import (
    DEFAULT_LEDGER_PATH,
    compute_summary_metrics,
    load_ledger,
)
from monitor_releases import (
    DEFAULT_RESULTS_PATH as DEFAULT_RELEASES_PATH,
)
from monitor_releases import (
    load_tracked_releases,
)

SCRATCHPAD_PATH = Path("/tmp/claude-glinet-comet-reversing/scratchpad.md")
GIST_ID_FILE = Path("/tmp/claude-glinet-comet-reversing/gist-id.txt")
TEMPLATE_DIR = Path(__file__).parent.parent / "templates"


def render_compliance_dashboard(
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    releases_path: Path = DEFAULT_RELEASES_PATH,
    gist_id: str = "",
) -> str:
    """Render the Markdown GPL compliance monitoring dashboard from TOML results."""
    ledger = load_ledger(ledger_path)
    metrics = compute_summary_metrics(ledger)
    releases = load_tracked_releases(releases_path)
    latest_rel = releases[0] if releases else None

    active_violations = [v for v in ledger.violations if v.status != "resolved"]
    recent_events = sorted(ledger.events, key=lambda e: e.date, reverse=True)[:5]

    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("gist-compliance-dashboard.md.j2")
    rendered: str = template.render(
        latest_version=latest_rel.version if latest_rel else metrics["latest_release_version"],
        latest_release_time=latest_rel.release_time
        if latest_rel
        else metrics["latest_ledger_date"],
        tracked_release_count=metrics["tracked_release_count"],
        first_notification_date=metrics["first_notification_date"],
        days_since_first_notification=metrics["days_since_first_notification"],
        open_violation_count=metrics["open_violation_count"],
        partial_violation_count=metrics["partial_violation_count"],
        resolved_violation_count=metrics["resolved_violation_count"],
        active_violations=active_violations,
        recent_events=recent_events,
        gist_id=gist_id,
    )
    return rendered


def publish_gist(gist_id: str, content: str, filename: str) -> None:
    """Upload *content* to an existing GitHub Gist using the `gh` CLI."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(content)
        temp_path = f.name

    try:
        subprocess.run(
            ["gh", "gist", "edit", gist_id, temp_path, "--filename", filename],
            check=True,
            capture_output=True,
        )
    finally:
        Path(temp_path).unlink(missing_ok=True)


def _update_scratchpad_gist(gist_id: str, dry_run: bool = False) -> int:
    """Legacy mode: render and publish scratchpad status."""
    if not SCRATCHPAD_PATH.exists():
        print(f"Error: Scratchpad not found at {SCRATCHPAD_PATH}", file=sys.stderr)
        return 1

    scratchpad_content = SCRATCHPAD_PATH.read_text(encoding="utf-8")
    timestamp = datetime.now().strftime("%Y-%m-%d %I:%M:%S %p %Z")
    scratchpad_content = re.sub(
        r"^\*\*Last Updated:\*\* .*",
        f"**Last Updated:** {timestamp}",
        scratchpad_content,
        flags=re.MULTILINE,
    )

    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("gist-status.md.j2")
    rendered = template.render(
        scratchpad_content=scratchpad_content,
        gist_id=gist_id,
    )

    if dry_run:
        print(rendered)
        return 0

    publish_gist(gist_id, rendered, filename="claude-status.md")
    print(f"Updated: https://gist.github.com/{gist_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for gist status & compliance dashboard updates."""
    parser = argparse.ArgumentParser(
        description="Update GitHub gist with scratchpad status or GPL compliance dashboard"
    )
    parser.add_argument(
        "--compliance",
        action="store_true",
        help="Render and publish the GPL compliance monitoring dashboard",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=DEFAULT_LEDGER_PATH,
        help="Path to compliance ledger TOML (default: results/compliance_ledger.toml)",
    )
    parser.add_argument(
        "--releases",
        type=Path,
        default=DEFAULT_RELEASES_PATH,
        help="Path to tracked firmware releases TOML",
    )
    parser.add_argument(
        "--gist-id",
        default=None,
        help="Explicit GitHub Gist ID (defaults to /tmp/.../gist-id.txt)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print rendered dashboard to stdout without updating GitHub Gist",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output path to write rendered Markdown",
    )
    args = parser.parse_args(argv)

    gist_id = args.gist_id
    if gist_id is None and GIST_ID_FILE.exists():
        gist_id = GIST_ID_FILE.read_text(encoding="utf-8").strip()

    if args.compliance:
        rendered = render_compliance_dashboard(
            ledger_path=args.ledger,
            releases_path=args.releases,
            gist_id=gist_id or "",
        )
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
            print(f"Wrote {args.output}", file=sys.stderr)
            return 0
        if args.dry_run:
            print(rendered)
            return 0
        if not gist_id:
            print(
                "Error: No gist ID provided. Pass --gist-id or run ./scripts/create-status-gist.sh",
                file=sys.stderr,
            )
            return 1
        publish_gist(gist_id, rendered, filename="gpl-compliance-dashboard.md")
        print(f"Updated: https://gist.github.com/{gist_id}")
        return 0

    if not gist_id:
        print(
            "Error: Gist not created yet. Run ./scripts/create-status-gist.sh first",
            file=sys.stderr,
        )
        return 1

    return _update_scratchpad_gist(gist_id, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
