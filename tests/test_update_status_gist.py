"""Tests for scripts/update-status-gist.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from compliance_ledger import build_ledger_toml, default_ledger, sync_releases_into_ledger
from monitor_releases import FirmwareRelease, build_releases_toml


def _load_gist_module() -> Any:
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "update-status-gist.py"
    spec = importlib.util.spec_from_file_location("update_status_gist", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _prepare_toml_fixtures(tmp_path: Path) -> tuple[Path, Path]:
    releases = [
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
            release_notes="Security fix",
        )
    ]
    releases_path = tmp_path / "firmware_releases.toml"
    releases_path.write_text(build_releases_toml(releases), encoding="utf-8")

    ledger = default_ledger()
    sync_releases_into_ledger(ledger, releases)
    ledger_path = tmp_path / "compliance_ledger.toml"
    ledger_path.write_text(build_ledger_toml(ledger), encoding="utf-8")
    return ledger_path, releases_path


class TestComplianceDashboardGist:
    """Test compliance monitoring dashboard rendering and CLI publishing."""

    def test_render_compliance_dashboard_includes_metrics_and_gaps(self, tmp_path: Path) -> None:
        mod = _load_gist_module()
        ledger_path, releases_path = _prepare_toml_fixtures(tmp_path)

        md = mod.render_compliance_dashboard(
            ledger_path=ledger_path,
            releases_path=releases_path,
            gist_id="abc123",
        )
        assert "Live GPL Compliance Dashboard" in md
        assert "`v1.10.3`" in md
        assert "GPL-001 (OPEN)" in md
        assert "https://gist.github.com/abc123" in md

    def test_cli_compliance_dry_run_and_output_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        mod = _load_gist_module()
        ledger_path, releases_path = _prepare_toml_fixtures(tmp_path)

        rc = mod.main(
            [
                "--compliance",
                "--ledger",
                str(ledger_path),
                "--releases",
                str(releases_path),
                "--dry-run",
            ]
        )
        assert rc == 0
        assert "Open Violations | 2" in capsys.readouterr().out

        out_md = tmp_path / "dashboard.md"
        rc_out = mod.main(
            [
                "--compliance",
                "--ledger",
                str(ledger_path),
                "--releases",
                str(releases_path),
                "--output",
                str(out_md),
            ]
        )
        assert rc_out == 0
        assert out_md.exists()
        assert "GPL-002 (OPEN)" in out_md.read_text(encoding="utf-8")

    def test_cli_compliance_publishes_via_gh_cli(self, tmp_path: Path) -> None:
        mod = _load_gist_module()
        ledger_path, releases_path = _prepare_toml_fixtures(tmp_path)

        with patch.object(mod.subprocess, "run", return_value=MagicMock(returncode=0)) as mock_run:
            rc = mod.main(
                [
                    "--compliance",
                    "--ledger",
                    str(ledger_path),
                    "--releases",
                    str(releases_path),
                    "--gist-id",
                    "deadbeef",
                ]
            )

        assert rc == 0
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert cmd[:4] == ["gh", "gist", "edit", "deadbeef"]
        assert "gpl-compliance-dashboard.md" in cmd

    def test_cli_compliance_missing_gist_id_errors(self, tmp_path: Path) -> None:
        mod = _load_gist_module()
        ledger_path, releases_path = _prepare_toml_fixtures(tmp_path)
        mod.GIST_ID_FILE = tmp_path / "no-gist-id.txt"

        rc = mod.main(
            [
                "--compliance",
                "--ledger",
                str(ledger_path),
                "--releases",
                str(releases_path),
            ]
        )
        assert rc == 1
