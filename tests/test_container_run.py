"""Tests for scripts/container_run.py."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import container_run as mod
import pytest


def test_validate_daemon_url_schemes() -> None:
    """validate_daemon_url should accept unix/tcp/ssh and reject unsafe or malformed URLs."""
    assert mod.validate_daemon_url("unix:///var/run/docker.sock") == "unix:///var/run/docker.sock"
    assert mod.validate_daemon_url("tcp://192.168.1.100:2376") == "tcp://192.168.1.100:2376"
    assert mod.validate_daemon_url("ssh://analyst@build-host") == "ssh://analyst@build-host"

    with pytest.raises(mod.ContainerConfigError, match="empty"):
        mod.validate_daemon_url("   ")
    with pytest.raises(mod.ContainerConfigError, match="Unsupported daemon_url scheme"):
        mod.validate_daemon_url("http://example.com:2375")
    with pytest.raises(mod.ContainerConfigError, match="embedded password"):
        mod.validate_daemon_url("tcp://user:secret@192.168.1.100:2376")
    with pytest.raises(mod.ContainerConfigError, match="socket path"):
        mod.validate_daemon_url("unix://")
    with pytest.raises(mod.ContainerConfigError, match="hostname"):
        mod.validate_daemon_url("tcp://")


def test_load_container_config_validation(tmp_path: Path) -> None:
    """load_container_config should enforce presence, enabled=true, and valid runtime."""
    missing = tmp_path / "docker-config.toml"
    with pytest.raises(mod.ContainerConfigError, match="not found"):
        mod.load_container_config(missing)

    no_section = tmp_path / "no-section.toml"
    no_section.write_text('foo = "bar"\n', encoding="utf-8")
    with pytest.raises(mod.ContainerConfigError, match="Missing"):
        mod.load_container_config(no_section)

    disabled = tmp_path / "disabled.toml"
    disabled.write_text(
        '[docker]\nenabled = false\ndaemon_url = "unix:///var/run/docker.sock"\n',
        encoding="utf-8",
    )
    with pytest.raises(mod.ContainerConfigError, match="disabled"):
        mod.load_container_config(disabled)

    bad_rt = tmp_path / "bad-rt.toml"
    bad_rt.write_text(
        '[docker]\nenabled = true\nruntime = "runc"\ndaemon_url = "unix:///var/run/docker.sock"\n',
        encoding="utf-8",
    )
    with pytest.raises(mod.ContainerConfigError, match="Unsupported runtime"):
        mod.load_container_config(bad_rt)

    valid_podman = tmp_path / "podman.toml"
    valid_podman.write_text(
        '[container]\nenabled = true\nruntime = "podman"\n'
        'daemon_url = "ssh://user@host"\ndefault_user = "1001:1001"\n',
        encoding="utf-8",
    )
    cfg = mod.load_container_config(valid_podman)
    assert cfg.runtime == "podman"
    assert cfg.daemon_url == "ssh://user@host"
    assert cfg.default_user == "1001:1001"
    assert mod.build_runtime_env(cfg)["CONTAINER_HOST"] == "ssh://user@host"


def test_build_secure_run_args_defaults_and_mounts() -> None:
    """build_secure_run_args should enforce least-privilege defaults and mount modes."""
    cfg = mod.ContainerConfig(enabled=True, daemon_url="unix:///var/run/docker.sock")
    spec = mod.ContainerRunSpec(
        image="glinet-firmware-analysis:latest",
        command=["binwalk", "-e", "/home/analysis/firmware/fw.img"],
        ro_mounts=["/host/fw:/home/analysis/firmware"],
        rw_mounts=["/host/out:/home/analysis/output"],
        cap_add=["sys_admin"],
    )
    args = mod.build_secure_run_args(cfg, spec)
    assert args[:9] == [
        "docker",
        "run",
        "--rm",
        "--user",
        "1000:1000",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--network=none",
        "--read-only",
    ]
    assert "--tmpfs" in args
    assert "--cap-add=SYS_ADMIN" in args
    assert "/host/fw:/home/analysis/firmware:ro" in args
    assert "/host/out:/home/analysis/output:rw" in args
    assert args[-4:] == [
        "glinet-firmware-analysis:latest",
        "binwalk",
        "-e",
        "/home/analysis/firmware/fw.img",
    ]

    with pytest.raises(mod.ContainerConfigError, match="empty"):
        mod.build_secure_run_args(cfg, mod.ContainerRunSpec(image=""))
    with pytest.raises(mod.ContainerConfigError, match="Invalid ro mount"):
        mod.build_secure_run_args(
            cfg, mod.ContainerRunSpec(image="alpine", ro_mounts=["missing-colon"])
        )
    with pytest.raises(mod.ContainerConfigError, match="paths required"):
        mod.build_secure_run_args(cfg, mod.ContainerRunSpec(image="alpine", rw_mounts=[":/dest"]))
    with pytest.raises(mod.ContainerConfigError, match="Invalid ro mount"):
        mod.build_secure_run_args(cfg, mod.ContainerRunSpec(image="alpine", ro_mounts=["/a:/b:rw"]))
    with pytest.raises(mod.ContainerConfigError, match="sensitive host mount"):
        mod.build_secure_run_args(
            cfg, mod.ContainerRunSpec(image="alpine", ro_mounts=["/var/run/docker.sock:/sock"])
        )
    with pytest.raises(mod.ContainerConfigError, match="Refusing root container user"):
        mod.build_secure_run_args(cfg, mod.ContainerRunSpec(image="alpine", user="0:0"))
    with pytest.raises(mod.ContainerConfigError, match="Refusing --cap-add=ALL"):
        mod.build_secure_run_args(cfg, mod.ContainerRunSpec(image="alpine", cap_add=["ALL"]))


def test_cli_check_dry_run_and_exec(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI should support --check, --dry-run, missing-binary error, and subprocess exec."""
    cfg_path = tmp_path / "docker-config.toml"
    cfg_path.write_text(
        '[docker]\nenabled = true\ndaemon_url = "tcp://192.168.1.100:2376"\n',
        encoding="utf-8",
    )

    with patch("container_run.shutil.which", return_value="/usr/bin/docker"):
        assert mod.main(["--config", str(cfg_path), "--check"]) == 0
        out = capsys.readouterr().out
        assert "[OK] Config valid" in out
        assert "[OK] Client binary available" in out

    with patch("container_run.shutil.which", return_value=None):
        assert mod.main(["--config", str(cfg_path), "--check"]) == 1
        assert "not found on PATH" in capsys.readouterr().out

    rc = mod.main(
        [
            "--config",
            str(cfg_path),
            "--dry-run",
            "--image",
            "ubuntu:22.04",
            "--",
            "echo",
            "test",
        ]
    )
    assert rc == 0
    dry_out = capsys.readouterr().out
    assert "DOCKER_HOST=tcp://192.168.1.100:2376" in dry_out
    assert "--cap-drop=ALL" in dry_out
    assert "ubuntu:22.04 echo test" in dry_out

    # Unconfigured config fails cleanly
    assert mod.main(["--config", str(tmp_path / "missing.toml"), "--dry-run", "--image", "x"]) == 1

    # Mocked execution passes DOCKER_HOST in env
    mock_proc = MagicMock(returncode=0)
    with (
        patch("container_run.shutil.which", return_value="/usr/bin/docker"),
        patch("container_run.subprocess.run", return_value=mock_proc) as run_mock,
    ):
        rc = mod.main(["--config", str(cfg_path), "--image", "ubuntu:22.04", "--", "echo", "hi"])
        assert rc == 0
        assert run_mock.call_args.kwargs["env"]["DOCKER_HOST"] == "tcp://192.168.1.100:2376"
