#!/usr/bin/env python3
"""
Render Jinja templates with analysis data.

Usage:
    ./scripts/render_template.py templates/test.md.j2 output/test.md
    ./scripts/render_template.py templates/test.md.j2  # outputs to stdout
"""

import sys
import traceback
from pathlib import Path
from typing import Any

import tomlkit
from jinja2 import Environment, FileSystemLoader, select_autoescape

# Add scripts directory to path so we can import analysis
sys.path.insert(0, str(Path(__file__).parent))

from analysis import TrackedValue, analyze, convert_to_tracked_values

# CLI argument counts
MIN_ARGS_REQUIRED = 2
OUTPUT_ARG_INDEX = 2


class FootnoteRegistry:
    """
    Registry for automatic footnote generation during template rendering.

    Tracks all footnotes and assigns sequential numbers.
    """

    def __init__(self) -> None:
        self.footnotes: list[tuple[str, str | None]] = []
        self.footnote_map: dict[tuple[str, str | None], int] = {}

    def add(self, tracked_value: TrackedValue) -> int:
        """
        Add a tracked value's source info to footnotes.

        Returns the footnote number.
        """
        key = (tracked_value.source, tracked_value.method)

        # Return existing footnote number if already registered
        if key in self.footnote_map:
            return self.footnote_map[key]

        # Add new footnote
        self.footnotes.append(key)
        footnote_num = len(self.footnotes)
        self.footnote_map[key] = footnote_num
        return footnote_num

    def render(self) -> str:
        """Render all collected footnotes as markdown."""
        if not self.footnotes:
            return ""

        lines = ["\n## Sources\n"]
        for i, (source, method) in enumerate(self.footnotes, 1):
            analyze_candidate = Path(f"scripts/analyze_{source}.py")
            direct_candidate = Path(f"scripts/{source}.py")
            if not analyze_candidate.exists() and direct_candidate.exists():
                script_link = f"[scripts/{source}.py](../scripts/{source}.py)"
            else:
                script_link = f"[scripts/analyze_{source}.py](../scripts/analyze_{source}.py)"
            if method:
                lines.append(f"[^{i}]: {script_link} - `{method}`")
            else:
                lines.append(f"[^{i}]: {script_link}")

        return "\n".join(lines)


def load_results(name: str, results_dir: Path | None = None) -> dict[str, Any]:
    """Read a committed TOML results file as TrackedValues without re-running analysis."""
    base = results_dir if results_dir is not None else Path("results")
    results_file = base / f"{name}.toml"
    if not results_file.exists():
        raise FileNotFoundError(f"Results file not found: {results_file}")
    raw: dict[str, Any] = tomlkit.loads(results_file.read_text(encoding="utf-8")).unwrap()
    return convert_to_tracked_values(raw, name)


def render_template(template_path: Path, output_path: Path | None = None) -> str:
    """
    Render a Jinja template with analysis functions available.

    Args:
        template_path: Path to .j2 template file
        output_path: Optional output path (if None, returns string)

    Returns:
        Rendered content as string
    """
    # Set up Jinja environment
    templates_dir = template_path.parent
    env = Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    # Create footnote registry for this render
    footnote_registry = FootnoteRegistry()

    def src_filter(value: object) -> str:
        """
        Jinja filter to render a value with source footnote.

        Usage in template:
            {{ kernel.offset | src }}

        If value is a TrackedValue, renders as "value[^N]" with footnote.
        Otherwise, just renders the value.
        """
        if isinstance(value, TrackedValue):
            footnote_num = footnote_registry.add(value)
            return f"{value.value}[^{footnote_num}]"
        return str(value)

    def render_footnotes() -> str:
        """Function to render all collected footnotes."""
        return footnote_registry.render()

    # Make functions available to templates
    env.globals["analyze"] = analyze
    env.globals["load_results"] = load_results
    env.globals["render_footnotes"] = render_footnotes
    env.filters["src"] = src_filter

    # Load and render template
    template = env.get_template(template_path.name)
    rendered: str = template.render()

    # Write to file or return
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        content = rendered if rendered.endswith("\n") else f"{rendered}\n"
        output_path.write_text(content, encoding="utf-8")
        print(f"Rendered: {template_path} -> {output_path}", file=sys.stderr)
    else:
        return rendered

    return rendered


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < MIN_ARGS_REQUIRED:
        print("Usage: render_template.py TEMPLATE [OUTPUT]", file=sys.stderr)
        print("\nExamples:", file=sys.stderr)
        print("  render_template.py templates/test.md.j2", file=sys.stderr)
        print("  render_template.py templates/test.md.j2 output/test.md", file=sys.stderr)
        sys.exit(1)

    template_path = Path(sys.argv[1])
    if not template_path.exists():
        print(f"Error: Template not found: {template_path}", file=sys.stderr)
        sys.exit(1)

    output_path = Path(sys.argv[OUTPUT_ARG_INDEX]) if len(sys.argv) > OUTPUT_ARG_INDEX else None

    try:
        rendered = render_template(template_path, output_path)
        if not output_path:
            # Print to stdout if no output file specified
            print(rendered)
    except Exception as e:
        print(f"Error rendering template: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
