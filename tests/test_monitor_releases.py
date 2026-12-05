"""Tests for scripts/monitor_releases.py."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import tomlkit
from monitor_releases import (
    FirmwareRelease,
    build_releases_toml,
    compute_sha256,
    detect_release_changes,
    diff_firmware_binaries,
    download_release,
    fetch_releases,
    load_tracked_releases,
    main,
    parse_api_response,
    strip_html,
    trigger_tier1_pipeline,
    version_sort_key,
)


def _sample_payload() -> dict[str, Any]:
    return {
        "code": 0,
        "info": [
            {
                "model": "RM1",
                "version": "1.7.2",
                "stage": "RELEASE",
                "release_time": "2026-03-20 09:37:37",
                "release_note": "<ul><li>Fixed HDMI EDID</li><li>Hardened rtty</li></ul>",
                "download": [
                    {
                        "compileTime": "2025-11-28 00:00:00",
                        "link": "https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.7.2.img",
                        "name": "glkvm-RM1-1.7.2.img",
                        "sha256": "AA" * 32,
                        "size": 1000,
                    }
                ],
            },
            {
                "model": "RM1",
                "version": "1.10.3",
                "stage": "RELEASE",
                "release_time": "2026-11-24 08:40:15",
                "release_note": "<p>Security &amp; stability update</p>",
                "download": [
                    {
                        "compileTime": "2026-11-22 17:20:41",
                        "link": "https://fw.gl-inet.com/kvm/rm1/release/glkvm-RM1-1.10.3.img",
                        "name": "glkvm-RM1-1.10.3.img",
                        "sha256": "BB" * 32,
                        "size": 2000,
                    }
                ],
            },
            {
                "model": "RM1",
                "version": "1.9.0",
                "stage": "RELEASE",
                "release_time": "2026-04-29 10:08:48",
                "release_note": "",
                "download": [],  # Entry with no download should be skipped
            },
        ],
    }


class TestParsingAndHelpers:
    """Test API JSON parsing and formatting helpers."""

    def test_version_sort_key_numeric_order(self) -> None:
        assert version_sort_key("1.10.3") > version_sort_key("1.9.2") > version_sort_key("1.7.2")
        assert version_sort_key("unknown") == (0,)

    def test_strip_html_cleans_tags_and_entities(self) -> None:
        raw = "<ul><li>One &amp; Two</li><li>Three</li></ul>"
        assert strip_html(raw) == "One & Two; Three"
        assert strip_html("") == ""

    def test_parse_api_response_sorts_newest_first(self) -> None:
        releases = parse_api_response(_sample_payload())
        assert [r.version for r in releases] == ["1.10.3", "1.7.2"]
        assert releases[0].sha256 == "bb" * 32
        assert releases[0].release_notes == "Security & stability update"
        assert releases[1].release_notes == "Fixed HDMI EDID; Hardened rtty"

    def test_parse_api_response_rejects_error_code(self) -> None:
        with pytest.raises(ValueError, match="error code"):
            parse_api_response({"code": 500, "info": []})

    def test_parse_api_response_rejects_non_list_info(self) -> None:
        with pytest.raises(ValueError, match="Expected 'info' list"):
            parse_api_response({"code": 0, "info": "bad"})

    @patch("urllib.request.urlopen")
    def test_fetch_releases_parses_http_response(self, mock_urlopen: Any) -> None:
        raw_bytes = json.dumps(_sample_payload()).encode("utf-8")
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = io.BytesIO(raw_bytes)
        mock_urlopen.return_value = mock_cm

        releases = fetch_releases(model="rm1")
        assert len(releases) == 2
        assert releases[0].version == "1.10.3"


class TestChangeDetectionAndToml:
    """Test release tracking TOML round-trip and change detection."""

    def test_toml_round_trip_and_determinism(self, tmp_path: Path) -> None:
        releases = parse_api_response(_sample_payload())
        first = build_releases_toml(releases)
        second = build_releases_toml(releases)
        assert first == second

        parsed = tomlkit.loads(first)
        assert parsed["release_count"] == 2
        assert parsed["latest_version"] == "1.10.3"
        assert parsed["latest_version_source"] == "monitor_releases"

        out = tmp_path / "firmware_releases.toml"
        out.write_text(first, encoding="utf-8")
        loaded = load_tracked_releases(out)
        assert loaded == releases

    def test_load_tracked_releases_missing_file(self, tmp_path: Path) -> None:
        assert load_tracked_releases(tmp_path / "nonexistent.toml") == []

    def test_detect_new_and_republished_releases(self) -> None:
        tracked = [
            FirmwareRelease(
                model="RM1",
                version="1.7.2",
                stage="RELEASE",
                release_time="2025-12-10 00:00:00",
                compile_time="2025-11-28 00:00:00",
                filename="glkvm-RM1-1.7.2.img",
                download_url="https://example/1.7.2.img",
                sha256="11" * 32,
                size=1000,
            )
        ]
        live = parse_api_response(_sample_payload())
        changes = detect_release_changes(tracked, live)
        by_ver = {c.version: c for c in changes}
        assert by_ver["1.10.3"].change_type == "new"
        assert by_ver["1.7.2"].change_type == "republished"
        assert by_ver["1.7.2"].old_sha256 == "11" * 32
        assert by_ver["1.7.2"].new_sha256 == "aa" * 32


class TestDownloadBinaryDiffAndPipeline:
    """Test downloading, SHA-256 verification, binary diff, and Tier 1 trigger."""

    @patch("urllib.request.urlopen")
    def test_download_release_verifies_hash_and_is_idempotent(
        self, mock_urlopen: Any, tmp_path: Path
    ) -> None:
        content = b"firmware-binary-payload-v1.10.3"
        expected_sha = hashlib.sha256(content).hexdigest()
        rel = FirmwareRelease(
            model="RM1",
            version="1.10.3",
            stage="RELEASE",
            release_time="2026-11-24 08:40:15",
            compile_time="2026-11-22 17:20:41",
            filename="glkvm-RM1-1.10.3.img",
            download_url="https://example/fw.img",
            sha256=expected_sha,
            size=len(content),
        )
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = io.BytesIO(content)
        mock_urlopen.return_value = mock_cm

        dest = download_release(rel, dest_dir=tmp_path)
        assert dest.exists()
        assert compute_sha256(dest) == expected_sha
        assert mock_urlopen.call_count == 1

        # Second call skips HTTP download because hash already matches
        dest2 = download_release(rel, dest_dir=tmp_path)
        assert dest2 == dest
        assert mock_urlopen.call_count == 1

    @patch("urllib.request.urlopen")
    def test_download_release_raises_on_hash_mismatch(
        self, mock_urlopen: Any, tmp_path: Path
    ) -> None:
        rel = FirmwareRelease(
            model="RM1",
            version="1.10.3",
            stage="RELEASE",
            release_time="2026-11-24 08:40:15",
            compile_time="2026-11-22 17:20:41",
            filename="bad.img",
            download_url="https://example/bad.img",
            sha256="00" * 32,
            size=5,
        )
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = io.BytesIO(b"wrong")
        mock_urlopen.return_value = mock_cm

        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            download_release(rel, dest_dir=tmp_path)
        assert not (tmp_path / "bad.img").exists()

    def test_diff_firmware_binaries_detects_exact_offset(self, tmp_path: Path) -> None:
        old_fw = tmp_path / "old.img"
        new_fw = tmp_path / "new.img"
        old_fw.write_bytes(b"AAAA0000BBBB")
        new_fw.write_bytes(b"AAAA0001BBBBCCCC")

        summary = diff_firmware_binaries(old_fw, new_fw, chunk_size=4)
        assert not summary.identical
        assert summary.size_delta == 4
        assert summary.first_diff_offset == 7
        assert summary.changed_chunks == 2
        assert summary.total_chunks == 4

    def test_diff_firmware_binaries_identical(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.img"
        f2 = tmp_path / "b.img"
        f1.write_bytes(b"same-bytes")
        f2.write_bytes(b"same-bytes")
        summary = diff_firmware_binaries(f1, f2, chunk_size=4)
        assert summary.identical
        assert summary.first_diff_offset is None
        assert summary.changed_chunks == 0

    @patch("subprocess.run")
    def test_trigger_tier1_pipeline_with_ghidra(self, mock_run: Any, tmp_path: Path) -> None:
        mock_run.return_value = MagicMock(returncode=0)
        fw = tmp_path / "fw.img"
        rc = trigger_tier1_pipeline(fw, run_ghidra=True, cwd=tmp_path)
        assert rc == 0
        assert mock_run.call_count == 2
        ghidra_cmd = mock_run.call_args_list[1].args[0]
        assert "scripts/analyze_ghidra.py" in ghidra_cmd
        assert str(fw) in ghidra_cmd

    def test_download_release_rejects_unsafe_inputs(self, tmp_path: Path) -> None:
        bad_name = FirmwareRelease(
            model="rm1",
            version="1.0.0",
            stage="RELEASE",
            filename="../escape.img",
            download_url="https://fw.gl-inet.com/x.img",
            release_time="2026-01-01 00:00:00",
            compile_time="2026-01-01 00:00:00",
            sha256="a" * 64,
            size=100,
        )
        with pytest.raises(ValueError, match="Unsafe release filename"):
            download_release(bad_name, dest_dir=tmp_path)

        bad_url = FirmwareRelease(
            model="rm1",
            version="1.0.0",
            stage="RELEASE",
            filename="ok.img",
            download_url="http://fw.gl-inet.com/x.img",
            release_time="2026-01-01 00:00:00",
            compile_time="2026-01-01 00:00:00",
            sha256="a" * 64,
            size=100,
        )
        with pytest.raises(ValueError, match="non-HTTPS"):
            download_release(bad_url, dest_dir=tmp_path)


class TestCli:
    """Test monitor_releases.py CLI modes."""

    def test_cli_write_and_check_new_from_input_json(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        json_file = tmp_path / "api.json"
        json_file.write_text(json.dumps(_sample_payload()), encoding="utf-8")
        results_file = tmp_path / "releases.toml"

        assert (
            main(["--input-json", str(json_file), "--results", str(results_file), "--write"]) == 0
        )
        assert results_file.exists()

        # Re-checking against written baseline reports no changes
        assert (
            main(["--input-json", str(json_file), "--results", str(results_file), "--check-new"])
            == 0
        )
        assert "No new or modified firmware releases detected." in capsys.readouterr().out

    def test_cli_diff_outputs_json(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        f1 = tmp_path / "old.img"
        f2 = tmp_path / "new.img"
        f1.write_bytes(b"abc")
        f2.write_bytes(b"abd")
        assert main(["--diff", str(f1), str(f2)]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["first_diff_offset"] == 2
