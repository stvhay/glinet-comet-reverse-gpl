#!/usr/bin/env python3
"""GL.iNet Comet (GL-RM1) firmware release poller, binary differ, and pipeline trigger.

Polls GL.iNet's official KVM firmware API (https://firmware-api.gl-inet.com/cloud-api/kvm),
detects new or silently re-published firmware images, verifies SHA-256 digests on download,
performs streaming binary diffs between firmware images, and optionally triggers the Tier 1
analysis pipeline on new releases.

Usage:
    uv run python3 scripts/monitor_releases.py --write
    uv run python3 scripts/monitor_releases.py --check-new
    uv run python3 scripts/monitor_releases.py --download 1.10.3
    uv run python3 scripts/monitor_releases.py --diff old.img new.img
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import tomlkit

DEFAULT_API_URL = "https://firmware-api.gl-inet.com/cloud-api/kvm"
DEFAULT_MODEL = "rm1"
DEFAULT_RESULTS_PATH = Path("results/firmware_releases.toml")
DEFAULT_DOWNLOAD_DIR = Path("downloads")
DEFAULT_CHUNK_SIZE = 65536
HTTP_TIMEOUT_SECONDS = 30

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_VERSION_PART_RE = re.compile(r"\d+")


@dataclass(frozen=True)
class FirmwareRelease:
    """Single firmware release entry from GL.iNet's firmware API."""

    model: str
    version: str
    stage: str
    release_time: str
    compile_time: str
    filename: str
    download_url: str
    sha256: str
    size: int
    release_notes: str = ""


@dataclass(frozen=True)
class ReleaseChange:
    """Detected change between tracked releases and the live API feed."""

    version: str
    change_type: str  # "new" or "republished"
    old_sha256: str
    new_sha256: str
    old_size: int
    new_size: int
    release_time: str


@dataclass(frozen=True)
class BinaryDiffSummary:
    """Streaming binary diff summary between two firmware images."""

    old_file: str
    new_file: str
    old_size: int
    new_size: int
    size_delta: int
    old_sha256: str
    new_sha256: str
    identical: bool
    first_diff_offset: int | None
    changed_chunks: int
    total_chunks: int
    chunk_size: int


def version_sort_key(version: str) -> tuple[int, ...]:
    """Convert a version string like '1.10.3' into a numeric comparison tuple."""
    parts = [int(m) for m in _VERSION_PART_RE.findall(version)]
    return tuple(parts) if parts else (0,)


def strip_html(raw_html: str) -> str:
    """Convert HTML release notes into clean, normalized plain text."""
    if not raw_html:
        return ""
    text = re.sub(r"</li>\s*", "; ", raw_html, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text.rstrip(";").strip()


def parse_api_response(payload: dict[str, Any]) -> list[FirmwareRelease]:
    """Parse GL.iNet `/cloud-api/kvm` JSON response into sorted FirmwareRelease entries."""
    if payload.get("code") not in (0, None):
        raise ValueError(f"GL.iNet API returned error code: {payload.get('code')}")

    info_list = payload.get("info", [])
    if not isinstance(info_list, list):
        raise ValueError("Expected 'info' list in GL.iNet API response")

    releases: list[FirmwareRelease] = []
    for entry in info_list:
        downloads = entry.get("download") or []
        if not downloads:
            continue
        primary = downloads[0]
        releases.append(
            FirmwareRelease(
                model=str(entry.get("model", "")),
                version=str(entry.get("version", "")),
                stage=str(entry.get("stage", "")),
                release_time=str(entry.get("release_time", "")),
                compile_time=str(primary.get("compileTime", "")),
                filename=str(primary.get("name", "")),
                download_url=str(primary.get("link", "")),
                sha256=str(primary.get("sha256", "")).lower(),
                size=int(primary.get("size", 0)),
                release_notes=strip_html(str(entry.get("release_note", ""))),
            )
        )

    return sorted(
        releases,
        key=lambda r: (version_sort_key(r.version), r.release_time),
        reverse=True,
    )


def fetch_releases(
    model: str = DEFAULT_MODEL,
    api_url: str = DEFAULT_API_URL,
    timeout: int = HTTP_TIMEOUT_SECONDS,
) -> list[FirmwareRelease]:
    """Fetch and parse firmware releases for *model* from GL.iNet's firmware API."""
    query = urlencode({"model": model})
    url = f"{api_url}?{query}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "glinet-comet-reversing/1.0 (+compliance-monitor)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
    return parse_api_response(payload)


def load_tracked_releases(path: Path) -> list[FirmwareRelease]:
    """Load previously recorded releases from a TOML results file."""
    if not path.exists():
        return []
    data: dict[str, Any] = tomlkit.loads(path.read_text(encoding="utf-8")).unwrap()
    raw_releases = data.get("releases", [])
    releases: list[FirmwareRelease] = []
    for item in raw_releases:
        releases.append(
            FirmwareRelease(
                model=str(item.get("model", "")),
                version=str(item.get("version", "")),
                stage=str(item.get("stage", "")),
                release_time=str(item.get("release_time", "")),
                compile_time=str(item.get("compile_time", "")),
                filename=str(item.get("filename", "")),
                download_url=str(item.get("download_url", "")),
                sha256=str(item.get("sha256", "")).lower(),
                size=int(item.get("size", 0)),
                release_notes=str(item.get("release_notes", "")),
            )
        )
    return releases


def detect_release_changes(
    tracked: list[FirmwareRelease],
    live: list[FirmwareRelease],
) -> list[ReleaseChange]:
    """Compare live releases against tracked baseline to find new or modified images."""
    tracked_by_ver = {r.version: r for r in tracked}
    changes: list[ReleaseChange] = []

    for rel in live:
        prev = tracked_by_ver.get(rel.version)
        if prev is None:
            changes.append(
                ReleaseChange(
                    version=rel.version,
                    change_type="new",
                    old_sha256="",
                    new_sha256=rel.sha256,
                    old_size=0,
                    new_size=rel.size,
                    release_time=rel.release_time,
                )
            )
        elif prev.sha256 != rel.sha256 or prev.size != rel.size:
            changes.append(
                ReleaseChange(
                    version=rel.version,
                    change_type="republished",
                    old_sha256=prev.sha256,
                    new_sha256=rel.sha256,
                    old_size=prev.size,
                    new_size=rel.size,
                    release_time=rel.release_time,
                )
            )

    return changes


def compute_sha256(path: Path, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Compute lowercase SHA-256 hex digest of a file using chunked reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def download_release(
    release: FirmwareRelease,
    dest_dir: Path = DEFAULT_DOWNLOAD_DIR,
    verify_hash: bool = True,
    timeout: int = HTTP_TIMEOUT_SECONDS,
) -> Path:
    """Download *release* to *dest_dir* and optionally verify its SHA-256 digest."""
    if Path(release.filename).name != release.filename or release.filename in ("", ".", ".."):
        raise ValueError(f"Unsafe release filename: {release.filename!r}")
    if not release.download_url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS download URL: {release.download_url!r}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / release.filename

    if dest_path.exists() and release.sha256 and compute_sha256(dest_path) == release.sha256:
        return dest_path

    tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
    req = urllib.request.Request(
        release.download_url,
        headers={"User-Agent": "glinet-comet-reversing/1.0 (+compliance-monitor)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, tmp_path.open("wb") as out:
            while chunk := resp.read(DEFAULT_CHUNK_SIZE):
                out.write(chunk)

        if verify_hash and release.sha256:
            actual = compute_sha256(tmp_path)
            if actual != release.sha256:
                raise ValueError(
                    f"SHA-256 mismatch for {release.filename}: "
                    f"expected {release.sha256}, got {actual}"
                )
        tmp_path.replace(dest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return dest_path


def diff_firmware_binaries(
    old_path: Path,
    new_path: Path,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> BinaryDiffSummary:
    """Compute a streaming binary diff between two firmware image files."""
    old_size = old_path.stat().st_size
    new_size = new_path.stat().st_size
    old_hash = hashlib.sha256()
    new_hash = hashlib.sha256()

    first_diff_offset: int | None = None
    changed_chunks = 0
    total_chunks = 0
    offset = 0

    with old_path.open("rb") as f_old, new_path.open("rb") as f_new:
        while True:
            c_old = f_old.read(chunk_size)
            c_new = f_new.read(chunk_size)
            if not c_old and not c_new:
                break
            if c_old:
                old_hash.update(c_old)
            if c_new:
                new_hash.update(c_new)
            total_chunks += 1
            if c_old != c_new:
                changed_chunks += 1
                if first_diff_offset is None:
                    min_len = min(len(c_old), len(c_new))
                    rel_diff = next(
                        (i for i in range(min_len) if c_old[i] != c_new[i]),
                        min_len,
                    )
                    first_diff_offset = offset + rel_diff
            offset += chunk_size

    old_sha = old_hash.hexdigest()
    new_sha = new_hash.hexdigest()
    return BinaryDiffSummary(
        old_file=old_path.name,
        new_file=new_path.name,
        old_size=old_size,
        new_size=new_size,
        size_delta=new_size - old_size,
        old_sha256=old_sha,
        new_sha256=new_sha,
        identical=(old_size == new_size and old_sha == new_sha),
        first_diff_offset=first_diff_offset,
        changed_chunks=changed_chunks,
        total_chunks=total_chunks,
        chunk_size=chunk_size,
    )


def trigger_tier1_pipeline(
    firmware_path: Path,
    run_ghidra: bool = False,
    cwd: Path | None = None,
) -> int:
    """Run Tier 1 analysis (`analyze.sh` and optionally Ghidra) on *firmware_path*."""
    cmd = ["./scripts/analyze.sh", "--force", str(firmware_path)]
    proc = subprocess.run(cmd, cwd=cwd, check=False)
    if proc.returncode != 0:
        return proc.returncode

    if run_ghidra:
        ghidra_proc = subprocess.run(
            ["uv", "run", "python3", "scripts/analyze_ghidra.py", str(firmware_path)],
            cwd=cwd,
            check=False,
        )
        return ghidra_proc.returncode

    return 0


def build_releases_toml(
    releases: list[FirmwareRelease],
    model: str = DEFAULT_MODEL,
    api_url: str = DEFAULT_API_URL,
) -> str:
    """Serialize firmware releases into deterministic TOML with source metadata."""
    ordered = sorted(
        releases,
        key=lambda r: (version_sort_key(r.version), r.release_time),
        reverse=True,
    )
    latest = ordered[0] if ordered else None
    latest_time = max((r.release_time for r in ordered), default="unknown")

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) Firmware Release Tracking"))
    doc.add(tomlkit.comment(f"Latest release timestamp: {latest_time}"))
    doc.add(tomlkit.comment(f"Method: GET {api_url}?model={model}"))
    doc.add(tomlkit.nl())

    source_name = "monitor_releases"
    method_str = f"GET {api_url}?model={model}"

    scalars: list[tuple[str, Any]] = [
        ("model", model.upper()),
        ("api_url", f"{api_url}?model={model}"),
        ("release_count", len(ordered)),
        ("latest_version", latest.version if latest else ""),
        ("latest_release_time", latest.release_time if latest else ""),
        ("latest_filename", latest.filename if latest else ""),
        ("latest_download_url", latest.download_url if latest else ""),
        ("latest_sha256", latest.sha256 if latest else ""),
        ("latest_size", latest.size if latest else 0),
        ("tracked_versions", [r.version for r in ordered]),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = source_name
        doc[f"{key}_method"] = method_str

    doc.add(tomlkit.nl())
    aot = tomlkit.aot()
    for rel in ordered:
        tbl = tomlkit.table()
        tbl["model"] = rel.model
        tbl["version"] = rel.version
        tbl["stage"] = rel.stage
        tbl["release_time"] = rel.release_time
        tbl["compile_time"] = rel.compile_time
        tbl["filename"] = rel.filename
        tbl["download_url"] = rel.download_url
        tbl["sha256"] = rel.sha256
        tbl["size"] = rel.size
        tbl["release_notes"] = rel.release_notes
        aot.append(tbl)
    doc["releases"] = aot

    result: str = tomlkit.dumps(doc)
    return result


def _build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for firmware release monitoring."""
    parser = argparse.ArgumentParser(
        description="Poll GL.iNet RM1 firmware releases, diff images, and trigger analysis"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Device model (default: rm1)")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="Firmware API base URL")
    parser.add_argument(
        "--input-json",
        type=Path,
        default=None,
        help="Read API JSON payload from local file instead of HTTP",
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=DEFAULT_RESULTS_PATH,
        help="Path to tracked firmware releases TOML",
    )
    parser.add_argument("--write", action="store_true", help="Write updated TOML to --results")
    parser.add_argument(
        "--check-new",
        action="store_true",
        help="Report new or republished releases compared to --results",
    )
    parser.add_argument(
        "--download",
        metavar="VERSION",
        default=None,
        help="Download and verify SHA-256 for the specified firmware version",
    )
    parser.add_argument(
        "--download-dir",
        type=Path,
        default=DEFAULT_DOWNLOAD_DIR,
        help="Directory for downloaded firmware images (default: downloads/)",
    )
    parser.add_argument(
        "--diff",
        nargs=2,
        metavar=("OLD_IMG", "NEW_IMG"),
        type=Path,
        default=None,
        help="Compute streaming binary diff between two local firmware images",
    )
    parser.add_argument(
        "--analyze-new",
        action="store_true",
        help="Download and run Tier 1 analysis pipeline on newly detected releases",
    )
    parser.add_argument(
        "--run-ghidra",
        action="store_true",
        help="Also invoke Ghidra headless pipeline with --analyze-new",
    )
    parser.add_argument(
        "--format",
        choices=("toml", "json"),
        default="toml",
        help="Output format (default: toml)",
    )
    return parser


def _print_changes(changes: list[ReleaseChange], output_format: str) -> None:
    """Print detected release changes in JSON or human-readable form."""
    if output_format == "json":
        print(json.dumps([asdict(c) for c in changes], indent=2))
    elif not changes:
        print("No new or modified firmware releases detected.")
    else:
        for change in changes:
            print(
                f"[{change.change_type.upper()}] v{change.version} "
                f"(release_time={change.release_time}, size={change.new_size}, "
                f"sha256={change.new_sha256[:16]}...)"
            )


def _run_pipeline_for_changes(
    changes: list[ReleaseChange],
    live_releases: list[FirmwareRelease],
    download_dir: Path,
    run_ghidra: bool,
) -> int:
    """Download and analyze each changed firmware release via Tier 1 pipeline."""
    live_by_ver = {r.version: r for r in live_releases}
    for change in changes:
        rel = live_by_ver[change.version]
        fw_path = download_release(rel, dest_dir=download_dir)
        rc = trigger_tier1_pipeline(fw_path, run_ghidra=run_ghidra)
        if rc != 0:
            print(f"Error: Tier 1 pipeline failed for {rel.version} (exit {rc})", file=sys.stderr)
            return rc
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for firmware release monitoring."""
    args = _build_parser().parse_args(argv)

    if args.diff is not None:
        summary = diff_firmware_binaries(args.diff[0], args.diff[1])
        print(json.dumps(asdict(summary), indent=2))
        return 0

    if args.input_json is not None:
        payload = json.loads(args.input_json.read_text(encoding="utf-8"))
        live_releases = parse_api_response(payload)
    else:
        live_releases = fetch_releases(model=args.model, api_url=args.api_url)

    changes = detect_release_changes(load_tracked_releases(args.results), live_releases)

    if args.download is not None:
        match = next((r for r in live_releases if r.version == args.download), None)
        if match is None:
            print(f"Error: version '{args.download}' not found in release feed", file=sys.stderr)
            return 1
        out_file = download_release(match, dest_dir=args.download_dir)
        print(f"Downloaded and verified: {out_file}")
        return 0

    if args.analyze_new:
        rc = _run_pipeline_for_changes(changes, live_releases, args.download_dir, args.run_ghidra)
        if rc != 0:
            return rc

    if args.check_new:
        _print_changes(changes, args.format)
        return 0

    toml_text = build_releases_toml(live_releases, model=args.model, api_url=args.api_url)
    if args.write:
        args.results.parent.mkdir(parents=True, exist_ok=True)
        args.results.write_text(toml_text, encoding="utf-8")
        print(f"Wrote {args.results} ({len(live_releases)} releases)", file=sys.stderr)
    elif args.format == "json":
        print(json.dumps([asdict(r) for r in live_releases], indent=2))
    else:
        print(toml_text)

    return 0


if __name__ == "__main__":
    sys.exit(main())
