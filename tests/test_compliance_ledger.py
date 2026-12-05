"""Tests for scripts/compliance_ledger.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import tomlkit
from compliance_ledger import (
    build_ledger_toml,
    compute_summary_metrics,
    default_ledger,
    diff_releases,
    format_diff_markdown,
    load_ledger,
    main,
    sync_releases_into_ledger,
)
from monitor_releases import FirmwareRelease, build_releases_toml


def _sample_releases() -> list[FirmwareRelease]:
    return [
        FirmwareRelease(
            model="RM1",
            version="1.10.3",
            stage="RELEASE",
            release_time="2026-11-24 08:40:15",
            compile_time="2026-11-22 17:20:41",
            filename="glkvm-RM1-1.10.3.img",
            download_url="https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.10.3.img",
            sha256="8c" * 32,
            size=189282840,
            release_notes="Hardened rtty",
        ),
        FirmwareRelease(
            model="RM1",
            version="1.7.2",
            stage="RELEASE",
            release_time="2025-12-10 00:00:00",
            compile_time="2025-11-28 00:00:00",
            filename="glkvm-RM1-1.7.2.img",
            download_url="https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2.img",
            sha256="d2" * 32,
            size=273547800,
            release_notes="Initial baseline",
        ),
    ]


class TestComplianceLedger:
    """Test ledger construction, sync, serialization, and round-trip."""

    def test_sync_releases_is_idempotent(self) -> None:
        ledger = default_ledger()
        releases = _sample_releases()

        added_first = sync_releases_into_ledger(ledger, releases)
        added_second = sync_releases_into_ledger(ledger, releases)

        assert added_first == 2
        assert added_second == 0
        assert [s.version for s in ledger.release_snapshots] == ["1.10.3", "1.7.2"]
        # v1.7.2 snapshot is marked analyzed
        snap_172 = next(s for s in ledger.release_snapshots if s.version == "1.7.2")
        assert snap_172.analyzed is True

    def test_toml_round_trip_and_determinism(self, tmp_path: Path) -> None:
        ledger = default_ledger()
        sync_releases_into_ledger(ledger, _sample_releases())

        toml_a = build_ledger_toml(ledger)
        toml_b = build_ledger_toml(ledger)
        assert toml_a == toml_b

        parsed = tomlkit.loads(toml_a)
        assert parsed["open_violation_count"] == 2
        assert parsed["partial_violation_count"] == 3
        assert parsed["resolved_violation_count"] == 3
        assert parsed["open_violation_count_source"] == "compliance_ledger"

        path = tmp_path / "compliance_ledger.toml"
        path.write_text(toml_a, encoding="utf-8")
        reloaded = load_ledger(path)
        assert compute_summary_metrics(reloaded) == compute_summary_metrics(ledger)
        assert len(reloaded.violations) == len(ledger.violations)
        assert len(reloaded.events) == len(ledger.events)
        assert len(reloaded.release_snapshots) == 2


class TestReleaseDiff:
    """Test release-to-release compliance diff reports."""

    def test_diff_releases_tracks_newly_resolved_and_persistent(self) -> None:
        ledger = default_ledger()
        sync_releases_into_ledger(ledger, _sample_releases())

        report = diff_releases(ledger, "1.7.2", "1.10.3")
        assert report.old_version == "1.7.2"
        assert report.new_version == "1.10.3"
        assert report.hash_changed is True
        assert report.size_delta == 189282840 - 273547800
        # BusyBox (GPL-005) and Coreutils/BlueZ/bcmdhd (GPL-006) resolved on 2026-01-23
        assert any("GPL-005" in item for item in report.newly_resolved)
        assert any("GPL-006" in item for item in report.newly_resolved)
        assert any("GPL-001" in item for item in report.persistent_open)
        assert any("GPL-003" in item for item in report.persistent_partial)

        md = format_diff_markdown(report)
        assert "# Firmware Compliance Diff: v1.7.2 → v1.10.3" in md
        assert "### Newly Resolved" in md
        assert "### Persistent Open Violations" in md

    def test_diff_releases_unknown_version_raises(self) -> None:
        ledger = default_ledger()
        with pytest.raises(ValueError, match="not found"):
            diff_releases(ledger, "0.0.1", "1.7.2")


class TestCli:
    """Test compliance_ledger.py CLI modes."""

    def test_cli_init_sync_write_and_diff(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        releases_path = tmp_path / "firmware_releases.toml"
        releases_path.write_text(build_releases_toml(_sample_releases()), encoding="utf-8")
        ledger_path = tmp_path / "compliance_ledger.toml"

        rc = main(
            [
                "--init",
                "--sync-releases",
                "--releases",
                str(releases_path),
                "--ledger",
                str(ledger_path),
                "--write",
            ]
        )
        assert rc == 0
        assert ledger_path.exists()

        rc_diff = main(
            [
                "--ledger",
                str(ledger_path),
                "--diff",
                "1.7.2",
                "1.10.3",
                "--format",
                "json",
            ]
        )
        assert rc_diff == 0
        diff_data = json.loads(capsys.readouterr().out)
        assert diff_data["old_version"] == "1.7.2"
        assert diff_data["new_version"] == "1.10.3"
