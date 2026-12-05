#!/usr/bin/env python3
"""GPL/LGPL compliance ledger, release diff reporter, and legal timeline data manager.

Maintains ``results/compliance_ledger.toml`` as a deterministic, structured record of
firmware releases, copyleft compliance violations, notification timestamps, and vendor
remediation milestones. Integrates with Jinja templates and the status gist dashboard.

Usage:
    uv run python3 scripts/compliance_ledger.py --sync-releases --write
    uv run python3 scripts/compliance_ledger.py --diff 1.7.2 1.10.3 --format markdown
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import tomlkit

sys.path.insert(0, str(Path(__file__).parent))

from monitor_releases import (
    DEFAULT_RESULTS_PATH as DEFAULT_RELEASES_PATH,
)
from monitor_releases import (
    FirmwareRelease,
    load_tracked_releases,
    version_sort_key,
)

DEFAULT_LEDGER_PATH = Path("results/compliance_ledger.toml")
VALID_VIOLATION_STATUSES = frozenset({"open", "partial", "resolved"})


@dataclass(frozen=True)
class ComplianceEvent:
    """Timestamped compliance milestone suitable for legal timeline reporting."""

    date: str  # ISO-8601 YYYY-MM-DD
    category: str  # analysis | notification | vendor_release | firmware_release | reconstruction
    title: str
    firmware_version: str = ""
    reference_url: str = ""
    evidence: str = ""


@dataclass(frozen=True)
class ViolationRecord:
    """Tracked GPL/LGPL compliance item across firmware versions."""

    id: str
    component: str
    license: str
    status: str  # open | partial | resolved
    first_detected_version: str
    latest_affected_version: str
    first_notified_date: str
    resolved_date: str = ""
    summary: str = ""
    evidence_ref: str = ""


@dataclass(frozen=True)
class ReleaseSnapshot:
    """Per-firmware-version compliance and artifact snapshot."""

    version: str
    release_date: str
    sha256: str
    size: int
    open_violations: int
    partial_violations: int
    resolved_violations: int
    analyzed: bool = False
    notes: str = ""


@dataclass
class ComplianceLedger:
    """Complete structured compliance ledger for a target device."""

    device: str
    first_notification_date: str
    events: list[ComplianceEvent] = field(default_factory=list)
    violations: list[ViolationRecord] = field(default_factory=list)
    release_snapshots: list[ReleaseSnapshot] = field(default_factory=list)


@dataclass(frozen=True)
class ReleaseDiffReport:
    """Structured compliance and binary metadata diff between two releases."""

    old_version: str
    new_version: str
    old_release_date: str
    new_release_date: str
    old_sha256: str
    new_sha256: str
    old_size: int
    new_size: int
    size_delta: int
    hash_changed: bool
    old_open_count: int
    new_open_count: int
    newly_resolved: list[str]
    newly_opened: list[str]
    persistent_open: list[str]
    persistent_partial: list[str]


def _extract_date_prefix(timestamp: str) -> str:
    """Normalize 'YYYY-MM-DD HH:MM:SS' or 'YYYY-MM-DD' to 'YYYY-MM-DD'."""
    return timestamp.strip()[:10]


def _parse_iso_date(raw: str) -> date:
    """Parse a YYYY-MM-DD prefix into a datetime.date."""
    return date.fromisoformat(_extract_date_prefix(raw))


def default_ledger() -> ComplianceLedger:
    """Construct the script-verified baseline compliance ledger for GL-RM1."""
    return ComplianceLedger(
        device="GL.iNet Comet (GL-RM1)",
        first_notification_date="2025-12-10",
        events=[
            ComplianceEvent(
                date="2025-12-10",
                category="analysis",
                title="Initial black-box GPL compliance analysis of RM1 firmware v1.7.2",
                firmware_version="1.7.2",
                reference_url="https://github.com/stvhay/glinet-comet-reverse-gpl",
                evidence="results/binwalk.toml, results/rootfs.toml, results/uboot.toml",
            ),
            ComplianceEvent(
                date="2025-12-10",
                category="notification",
                title="Community GPL source code request posted on GL.iNet forum",
                firmware_version="1.7.2",
                reference_url="https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955",
                evidence="docs/GPL-COMPLIANCE-ANALYSIS.md",
            ),
            ComplianceEvent(
                date="2026-01-15",
                category="vendor_release",
                title="GL.iNet published initial squashed kernel-4.19 and buildroot-2018 repos",
                firmware_version="1.7.2",
                reference_url="https://github.com/gl-inet/kernel-4.19/issues/1",
                evidence="results/bsp_repos.toml",
            ),
            ComplianceEvent(
                date="2026-01-23",
                category="vendor_release",
                title=(
                    "GL.iNet updated kernel-4.19 (RM1 DTS/defconfig) "
                    "and buildroot-2018 (RM1 defconfig/overlays)"
                ),
                firmware_version="1.7.2",
                reference_url="https://github.com/gl-inet/kernel-4.19",
                evidence="results/bsp_repos.toml",
            ),
            ComplianceEvent(
                date="2026-03-20",
                category="firmware_release",
                title=(
                    "GL.iNet re-published legacy RM1 images with 64-byte trailer "
                    "and shipped v1.8.0-v1.8.2"
                ),
                firmware_version="1.8.2",
                reference_url="https://firmware-api.gl-inet.com/cloud-api/kvm?model=rm1",
                evidence="results/firmware_releases.toml",
            ),
            ComplianceEvent(
                date="2026-06-11",
                category="vendor_release",
                title="GL.iNet published glkvm-opensdk-rv1126 build wrapper and cross-toolchains",
                firmware_version="1.9.2",
                reference_url="https://github.com/gl-inet/glkvm-opensdk-rv1126",
                evidence="results/bsp_repos.toml",
            ),
            ComplianceEvent(
                date="2026-11-24",
                category="firmware_release",
                title="GL.iNet released RM1 firmware v1.10.3",
                firmware_version="1.10.3",
                reference_url="https://firmware-api.gl-inet.com/cloud-api/kvm?model=rm1",
                evidence="results/firmware_releases.toml",
            ),
            ComplianceEvent(
                date="2026-12-05",
                category="reconstruction",
                title=(
                    "Completed kernel/Buildroot/uStreamer parity audits and clean-room DIY drivers"
                ),
                firmware_version="1.7.2",
                reference_url="https://github.com/stvhay/glinet-comet-reverse-gpl/pull/135",
                evidence=(
                    "results/kernel_upstream.toml, results/buildroot_upstream.toml, "
                    "results/kernel_drivers.toml, results/ustreamer_rv1126.toml"
                ),
            ),
        ],
        violations=[
            ViolationRecord(
                id="GPL-001",
                component="uStreamer 6.37 (custom RV1126 encoders)",
                license="GPL-3.0",
                status="open",
                first_detected_version="1.7.2",
                latest_affected_version="1.10.3",
                first_notified_date="2025-12-10",
                summary=(
                    "Modified GPL-3.0 uStreamer with custom RV1126 H.264/H.265/MJPEG backend "
                    "absent from all public GL.iNet repos."
                ),
                evidence_ref="results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot",
            ),
            ViolationRecord(
                id="GPL-002",
                component="U-Boot 2017.09",
                license="GPL-2.0+",
                status="open",
                first_detected_version="1.7.2",
                latest_affected_version="1.10.3",
                first_notified_date="2025-12-10",
                summary=(
                    "Modified U-Boot 2017.09 bootloader source completely unpublished "
                    "and omitted from glkvm-opensdk-rv1126."
                ),
                evidence_ref="results/bsp_repos.toml#sdk_uboot_present",
            ),
            ViolationRecord(
                id="GPL-003",
                component="Linux Kernel 4.19.111 (lt6911c, gl_hw_info, RM1 DTS delta)",
                license="GPL-2.0",
                status="partial",
                first_detected_version="1.7.2",
                latest_affected_version="1.10.3",
                first_notified_date="2025-12-10",
                summary=(
                    "Base kernel & RM1 DTS/defconfig published, but 2 compiled-in drivers "
                    "(lt6911c, gl_hw_info) missing and 15 semantic DTB diffs remain."
                ),
                evidence_ref="results/kernel_upstream.toml#missing_driver_count",
            ),
            ViolationRecord(
                id="GPL-004",
                component="Buildroot RM1 defconfig & upgraded copyleft recipes",
                license="GPL-2.0+ / GPL-3.0",
                status="partial",
                first_detected_version="1.7.2",
                latest_affected_version="1.10.3",
                first_notified_date="2025-12-10",
                summary=(
                    "42 audited copyleft packages: 16 enabled & matched, 21 not enabled in "
                    "RM1 defconfig, 4 version mismatches (janus, htop, wg, i2c-tools)."
                ),
                evidence_ref="results/buildroot_upstream.toml#copyleft_version_mismatch_count",
            ),
            ViolationRecord(
                id="LGPL-001",
                component="FFmpeg 4.1.3 & glibc 2.28 re-linking documentation",
                license="LGPL-3.0 / LGPL-2.1+",
                status="partial",
                first_detected_version="1.7.2",
                latest_affected_version="1.10.3",
                first_notified_date="2025-12-10",
                summary=(
                    "FFmpeg recipe exists (LGPL-3.0) but disabled in RM1 defconfig; bundled "
                    "toolchain glibc source offer and re-linking guidance missing."
                ),
                evidence_ref="results/buildroot_upstream.toml#ffmpeg_enabled_in_rm1_defconfig",
            ),
            ViolationRecord(
                id="GPL-005",
                component="BusyBox 1.27.2",
                license="GPL-2.0",
                status="resolved",
                first_detected_version="1.7.2",
                latest_affected_version="1.7.2",
                first_notified_date="2025-12-10",
                resolved_date="2026-01-23",
                summary="Exact .config match (0 diffs) verified in gl-inet/buildroot-2018.",
                evidence_ref="results/buildroot_upstream.toml#busybox_config_exact_match",
            ),
            ViolationRecord(
                id="GPL-006",
                component="GNU Coreutils 8.30, BlueZ 5.50, and bcmdhd WiFi driver",
                license="GPL-2.0 / GPL-3.0+",
                status="resolved",
                first_detected_version="1.7.2",
                latest_affected_version="1.7.2",
                first_notified_date="2025-12-10",
                resolved_date="2026-01-23",
                summary="Published and enabled in gl-inet/buildroot-2018 and gl-inet/kernel-4.19.",
                evidence_ref="results/buildroot_upstream.toml#copyleft_enabled_match_count",
            ),
            ViolationRecord(
                id="GPL-007",
                component="KVMD Application (gl-inet/glkvm)",
                license="GPL-3.0",
                status="resolved",
                first_detected_version="1.7.2",
                latest_affected_version="1.7.2",
                first_notified_date="2025-12-10",
                resolved_date="2025-12-10",
                summary="Publicly available under GPL-3.0 at gl-inet/glkvm.",
                evidence_ref="results/network_services.toml#web_frameworks",
            ),
        ],
        release_snapshots=[],
    )


def _status_counts_on_date(
    violations: list[ViolationRecord],
    as_of: str,
) -> tuple[int, int, int]:
    """Compute (open, partial, resolved) counts as of a YYYY-MM-DD date."""
    target = _parse_iso_date(as_of)
    open_c = 0
    partial_c = 0
    resolved_c = 0
    for v in violations:
        if (
            v.status == "resolved"
            and v.resolved_date
            and _parse_iso_date(v.resolved_date) <= target
        ):
            resolved_c += 1
        elif v.status == "partial":
            partial_c += 1
        else:
            open_c += 1
    return open_c, partial_c, resolved_c


def sync_releases_into_ledger(
    ledger: ComplianceLedger,
    releases: list[FirmwareRelease],
) -> int:
    """Idempotently sync FirmwareRelease records into ledger.release_snapshots.

    Returns the number of newly added release snapshots.
    """
    existing_by_ver = {snap.version: snap for snap in ledger.release_snapshots}
    added = 0
    updated_snapshots: list[ReleaseSnapshot] = []

    ordered = sorted(
        releases,
        key=lambda r: (version_sort_key(r.version), r.release_time),
        reverse=True,
    )
    for rel in ordered:
        rel_date = _extract_date_prefix(rel.release_time)
        open_c, partial_c, resolved_c = _status_counts_on_date(ledger.violations, rel_date)
        prev = existing_by_ver.get(rel.version)
        if prev is None:
            added += 1
            analyzed = rel.version == "1.7.2"
            notes = (
                "Full Tier 1 + kernel/Buildroot/driver/uStreamer audit complete"
                if analyzed
                else "Tracked via GL.iNet firmware API; pending deep Tier 1 diff"
            )
        else:
            analyzed = prev.analyzed
            notes = prev.notes

        updated_snapshots.append(
            ReleaseSnapshot(
                version=rel.version,
                release_date=rel_date,
                sha256=rel.sha256,
                size=rel.size,
                open_violations=open_c,
                partial_violations=partial_c,
                resolved_violations=resolved_c,
                analyzed=analyzed,
                notes=notes,
            )
        )

    ledger.release_snapshots = updated_snapshots
    return added


def load_ledger(path: Path) -> ComplianceLedger:
    """Load a ComplianceLedger from a TOML file."""
    data: dict[str, Any] = tomlkit.loads(path.read_text(encoding="utf-8")).unwrap()
    events = [
        ComplianceEvent(
            date=str(e["date"]),
            category=str(e["category"]),
            title=str(e["title"]),
            firmware_version=str(e.get("firmware_version", "")),
            reference_url=str(e.get("reference_url", "")),
            evidence=str(e.get("evidence", "")),
        )
        for e in data.get("events", [])
    ]
    violations = [
        ViolationRecord(
            id=str(v["id"]),
            component=str(v["component"]),
            license=str(v["license"]),
            status=str(v["status"]),
            first_detected_version=str(v["first_detected_version"]),
            latest_affected_version=str(v["latest_affected_version"]),
            first_notified_date=str(v["first_notified_date"]),
            resolved_date=str(v.get("resolved_date", "")),
            summary=str(v.get("summary", "")),
            evidence_ref=str(v.get("evidence_ref", "")),
        )
        for v in data.get("violations", [])
    ]
    snapshots = [
        ReleaseSnapshot(
            version=str(s["version"]),
            release_date=str(s["release_date"]),
            sha256=str(s["sha256"]),
            size=int(s["size"]),
            open_violations=int(s["open_violations"]),
            partial_violations=int(s["partial_violations"]),
            resolved_violations=int(s["resolved_violations"]),
            analyzed=bool(s.get("analyzed", False)),
            notes=str(s.get("notes", "")),
        )
        for s in data.get("release_snapshots", [])
    ]
    return ComplianceLedger(
        device=str(data.get("device", "GL.iNet Comet (GL-RM1)")),
        first_notification_date=str(data.get("first_notification_date", "2025-12-10")),
        events=events,
        violations=violations,
        release_snapshots=snapshots,
    )


def compute_summary_metrics(ledger: ComplianceLedger) -> dict[str, Any]:
    """Derive deterministic summary metrics from a ComplianceLedger."""
    open_count = sum(1 for v in ledger.violations if v.status == "open")
    partial_count = sum(1 for v in ledger.violations if v.status == "partial")
    resolved_count = sum(1 for v in ledger.violations if v.status == "resolved")

    all_dates = [
        *(e.date for e in ledger.events if e.date),
        *(s.release_date for s in ledger.release_snapshots if s.release_date),
        ledger.first_notification_date,
    ]
    latest_date_str = max(all_dates)
    days_elapsed = (
        _parse_iso_date(latest_date_str) - _parse_iso_date(ledger.first_notification_date)
    ).days

    latest_rel = ledger.release_snapshots[0].version if ledger.release_snapshots else ""
    return {
        "device": ledger.device,
        "first_notification_date": ledger.first_notification_date,
        "latest_ledger_date": latest_date_str,
        "days_since_first_notification": max(days_elapsed, 0),
        "tracked_release_count": len(ledger.release_snapshots),
        "latest_release_version": latest_rel,
        "event_count": len(ledger.events),
        "total_violation_count": len(ledger.violations),
        "open_violation_count": open_count,
        "partial_violation_count": partial_count,
        "resolved_violation_count": resolved_count,
    }


def _build_events_aot(events: list[ComplianceEvent]) -> Any:
    """Build TOML array-of-tables for chronological compliance events."""
    events_aot = tomlkit.aot()
    for ev in sorted(events, key=lambda e: (e.date, e.category, e.title)):
        tbl = tomlkit.table()
        tbl["date"] = ev.date
        tbl["category"] = ev.category
        tbl["title"] = ev.title
        tbl["firmware_version"] = ev.firmware_version
        tbl["reference_url"] = ev.reference_url
        tbl["evidence"] = ev.evidence
        events_aot.append(tbl)
    return events_aot


def _build_violations_aot(violations: list[ViolationRecord]) -> Any:
    """Build TOML array-of-tables for tracked compliance violations."""
    violations_aot = tomlkit.aot()
    for v in violations:
        if v.status not in VALID_VIOLATION_STATUSES:
            raise ValueError(f"Invalid violation status '{v.status}' for {v.id}")
        tbl = tomlkit.table()
        tbl["id"] = v.id
        tbl["component"] = v.component
        tbl["license"] = v.license
        tbl["status"] = v.status
        tbl["first_detected_version"] = v.first_detected_version
        tbl["latest_affected_version"] = v.latest_affected_version
        tbl["first_notified_date"] = v.first_notified_date
        tbl["resolved_date"] = v.resolved_date
        tbl["summary"] = v.summary
        tbl["evidence_ref"] = v.evidence_ref
        violations_aot.append(tbl)
    return violations_aot


def _build_snapshots_aot(snapshots: list[ReleaseSnapshot]) -> Any:
    """Build TOML array-of-tables for per-release compliance snapshots."""
    snaps_aot = tomlkit.aot()
    for s in sorted(
        snapshots,
        key=lambda r: (version_sort_key(r.version), r.release_date),
        reverse=True,
    ):
        tbl = tomlkit.table()
        tbl["version"] = s.version
        tbl["release_date"] = s.release_date
        tbl["sha256"] = s.sha256
        tbl["size"] = s.size
        tbl["open_violations"] = s.open_violations
        tbl["partial_violations"] = s.partial_violations
        tbl["resolved_violations"] = s.resolved_violations
        tbl["analyzed"] = s.analyzed
        tbl["notes"] = s.notes
        snaps_aot.append(tbl)
    return snaps_aot


def build_ledger_toml(ledger: ComplianceLedger) -> str:
    """Serialize a ComplianceLedger to deterministic TOML with source metadata."""
    metrics = compute_summary_metrics(ledger)
    source_name = "compliance_ledger"
    method_str = "uv run python3 scripts/compliance_ledger.py --sync-releases --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) GPL/LGPL Compliance Ledger"))
    doc.add(tomlkit.comment(f"Latest ledger date: {metrics['latest_ledger_date']}"))
    doc.add(tomlkit.comment(f"Method: {method_str}"))
    doc.add(tomlkit.nl())

    for key, val in metrics.items():
        doc[key] = val
        doc[f"{key}_source"] = source_name
        doc[f"{key}_method"] = method_str

    doc.add(tomlkit.nl())
    doc["events"] = _build_events_aot(ledger.events)
    doc.add(tomlkit.nl())
    doc["violations"] = _build_violations_aot(ledger.violations)
    doc.add(tomlkit.nl())
    doc["release_snapshots"] = _build_snapshots_aot(ledger.release_snapshots)

    result: str = tomlkit.dumps(doc)
    return result


def diff_releases(
    ledger: ComplianceLedger,
    old_version: str,
    new_version: str,
) -> ReleaseDiffReport:
    """Compare compliance status and artifact metadata between two firmware versions."""
    by_ver = {s.version: s for s in ledger.release_snapshots}
    if old_version not in by_ver:
        raise ValueError(f"Release version '{old_version}' not found in compliance ledger")
    if new_version not in by_ver:
        raise ValueError(f"Release version '{new_version}' not found in compliance ledger")

    old_snap = by_ver[old_version]
    new_snap = by_ver[new_version]
    old_date = _parse_iso_date(old_snap.release_date)
    new_date = _parse_iso_date(new_snap.release_date)

    newly_resolved: list[str] = []
    newly_opened: list[str] = []
    persistent_open: list[str] = []
    persistent_partial: list[str] = []

    for v in ledger.violations:
        label = f"{v.id}: {v.component} ({v.license})"
        resolved_dt = _parse_iso_date(v.resolved_date) if v.resolved_date else None
        was_resolved = resolved_dt is not None and resolved_dt <= old_date
        is_resolved = resolved_dt is not None and resolved_dt <= new_date

        if not was_resolved and is_resolved:
            newly_resolved.append(label)
        elif was_resolved and not is_resolved:
            newly_opened.append(label)
        elif not is_resolved:
            if v.status == "partial":
                persistent_partial.append(label)
            else:
                persistent_open.append(label)

    return ReleaseDiffReport(
        old_version=old_snap.version,
        new_version=new_snap.version,
        old_release_date=old_snap.release_date,
        new_release_date=new_snap.release_date,
        old_sha256=old_snap.sha256,
        new_sha256=new_snap.sha256,
        old_size=old_snap.size,
        new_size=new_snap.size,
        size_delta=new_snap.size - old_snap.size,
        hash_changed=(old_snap.sha256 != new_snap.sha256),
        old_open_count=old_snap.open_violations,
        new_open_count=new_snap.open_violations,
        newly_resolved=newly_resolved,
        newly_opened=newly_opened,
        persistent_open=persistent_open,
        persistent_partial=persistent_partial,
    )


def format_diff_markdown(report: ReleaseDiffReport) -> str:
    """Format a ReleaseDiffReport as concise Markdown."""
    hash_status = "Changed" if report.hash_changed else "Identical"
    open_delta = report.new_open_count - report.old_open_count
    lines = [
        f"# Firmware Compliance Diff: v{report.old_version} → v{report.new_version}",
        "",
        "| Field | Previous | Current | Delta |",
        "|---|---|---|---|",
        f"| Version | `v{report.old_version}` | `v{report.new_version}` | - |",
        f"| Release Date | {report.old_release_date} | {report.new_release_date} | - |",
        (
            f"| Image Size (bytes) | {report.old_size:,} | {report.new_size:,} "
            f"| {report.size_delta:+,} |"
        ),
        (
            f"| SHA-256 (prefix) | `{report.old_sha256[:16]}` "
            f"| `{report.new_sha256[:16]}` | {hash_status} |"
        ),
        (
            f"| Open Violations | {report.old_open_count} | {report.new_open_count} "
            f"| {open_delta:+d} |"
        ),
        "",
        "## Compliance Changes",
        "",
    ]

    if report.newly_resolved:
        lines.append("### Newly Resolved")
        lines.extend(f"- {item}" for item in report.newly_resolved)
        lines.append("")

    if report.newly_opened:
        lines.append("### Newly Opened")
        lines.extend(f"- {item}" for item in report.newly_opened)
        lines.append("")

    if report.persistent_open:
        lines.append("### Persistent Open Violations")
        lines.extend(f"- {item}" for item in report.persistent_open)
        lines.append("")

    if report.persistent_partial:
        lines.append("### Persistent Partial Compliance")
        lines.extend(f"- {item}" for item in report.persistent_partial)
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for compliance ledger operations."""
    parser = argparse.ArgumentParser(
        description="Manage GL.iNet RM1 GPL compliance ledger and generate release diff reports"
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
        help="Path to tracked firmware releases TOML (default: results/firmware_releases.toml)",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize ledger from script-verified baseline",
    )
    parser.add_argument(
        "--sync-releases",
        action="store_true",
        help="Sync releases from --releases into ledger release snapshots",
    )
    parser.add_argument(
        "--diff",
        nargs=2,
        metavar=("OLD_VER", "NEW_VER"),
        default=None,
        help="Generate compliance diff report between two tracked firmware versions",
    )
    parser.add_argument("--write", action="store_true", help="Write updated ledger to --ledger")
    parser.add_argument(
        "--format",
        choices=("toml", "json", "markdown"),
        default="toml",
        help="Output format (default: toml)",
    )
    args = parser.parse_args(argv)

    ledger = default_ledger() if args.init or not args.ledger.exists() else load_ledger(args.ledger)

    if args.sync_releases:
        releases = load_tracked_releases(args.releases)
        added = sync_releases_into_ledger(ledger, releases)
        print(f"Synced {len(releases)} releases ({added} new snapshots)", file=sys.stderr)

    if args.diff is not None:
        report = diff_releases(ledger, args.diff[0], args.diff[1])
        if args.format == "json":
            print(json.dumps(asdict(report), indent=2))
        else:
            print(format_diff_markdown(report))
        return 0

    toml_text = build_ledger_toml(ledger)
    if args.write:
        args.ledger.parent.mkdir(parents=True, exist_ok=True)
        args.ledger.write_text(toml_text, encoding="utf-8")
        print(f"Wrote {args.ledger}", file=sys.stderr)
    elif args.format == "json":
        print(json.dumps(compute_summary_metrics(ledger), indent=2))
    else:
        print(toml_text)

    return 0


if __name__ == "__main__":
    sys.exit(main())
