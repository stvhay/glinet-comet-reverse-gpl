#!/usr/bin/env python3
"""Config-gated, least-privilege container runner for isolated firmware analysis.

Reads ``.claude/docker-config.toml`` (gitignored) and refuses to invoke any
container runtime unless explicitly enabled with a valid daemon URL
(``unix://``, ``tcp://``, or ``ssh://``). Supports pluggable runtimes
(``docker`` and ``podman``) and enforces hardened defaults:

- Non-root execution (``--user 1000:1000``)
- All Linux capabilities dropped (``--cap-drop=ALL``)
- No privilege escalation (``--security-opt=no-new-privileges``)
- Read-only root filesystem (``--read-only``) + bounded ``/tmp`` tmpfs
- Network isolation by default (``--network=none``)

Usage:
    uv run python3 scripts/container_run.py --check
    uv run python3 scripts/container_run.py --dry-run --image firmware-analysis:latest -- binwalk -h
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import tomlkit

DEFAULT_CONFIG_PATH = Path(".claude/docker-config.toml")
ALLOWED_SCHEMES = frozenset({"unix", "tcp", "ssh"})
ALLOWED_RUNTIMES = frozenset({"docker", "podman"})
DEFAULT_USER = "1000:1000"
DEFAULT_TMPFS = "/tmp:rw,noexec,nosuid,size=256m"
DEFAULT_NETWORK = "none"


class ContainerConfigError(ValueError):
    """Raised when container access is unconfigured, disabled, or unsafe."""


@dataclass(frozen=True)
class ContainerConfig:
    """Validated container runtime configuration loaded from TOML."""

    enabled: bool
    daemon_url: str
    runtime: str = "docker"
    default_user: str = DEFAULT_USER
    default_network: str = DEFAULT_NETWORK


@dataclass(frozen=True)
class ContainerRunSpec:
    """Parameters for building a hardened ``docker run`` / ``podman run`` command."""

    image: str
    command: list[str] = field(default_factory=list)
    user: str = DEFAULT_USER
    network: str = DEFAULT_NETWORK
    read_only: bool = True
    tmpfs: str = DEFAULT_TMPFS
    ro_mounts: list[str] = field(default_factory=list)
    rw_mounts: list[str] = field(default_factory=list)
    cap_add: list[str] = field(default_factory=list)


def validate_daemon_url(daemon_url: str) -> str:
    """Validate *daemon_url* scheme and reject inline credentials."""
    cleaned = daemon_url.strip()
    if not cleaned:
        raise ContainerConfigError(
            "Container daemon_url is empty. Set daemon_url in .claude/docker-config.toml "
            "(e.g. unix:///var/run/docker.sock, tcp://host:2376, or ssh://user@host)."
        )
    parsed = urlparse(cleaned)
    if parsed.scheme not in ALLOWED_SCHEMES:
        allowed = ", ".join(sorted(ALLOWED_SCHEMES))
        raise ContainerConfigError(
            f"Unsupported daemon_url scheme {parsed.scheme!r}. Allowed schemes: {allowed}."
        )
    if parsed.password is not None:
        raise ContainerConfigError(
            "Refusing daemon_url with embedded password. Use TLS certificates or SSH keys instead."
        )
    if parsed.scheme == "unix" and not parsed.path:
        raise ContainerConfigError("unix:// daemon_url must include a socket path.")
    if parsed.scheme in ("tcp", "ssh") and not parsed.hostname:
        raise ContainerConfigError(f"{parsed.scheme}:// daemon_url must include a hostname.")
    return cleaned


def load_container_config(config_path: Path = DEFAULT_CONFIG_PATH) -> ContainerConfig:
    """Load and validate container configuration from *config_path*."""
    if not config_path.exists():
        raise ContainerConfigError(
            f"Container config not found at {config_path}. "
            "Container access is disabled by default. Copy containers/docker-config.toml.example "
            f"to {config_path} and set enabled = true and daemon_url."
        )

    data = tomlkit.loads(config_path.read_text(encoding="utf-8"))
    section = data.get("docker") or data.get("container")
    if not isinstance(section, dict):
        raise ContainerConfigError(f"Missing [docker] (or [container]) section in {config_path}.")

    enabled = bool(section.get("enabled", False))
    if not enabled:
        raise ContainerConfigError(
            f"Container access is disabled (enabled = false) in {config_path}."
        )

    runtime = str(section.get("runtime", "docker")).strip().lower()
    if runtime not in ALLOWED_RUNTIMES:
        allowed_rt = ", ".join(sorted(ALLOWED_RUNTIMES))
        raise ContainerConfigError(f"Unsupported runtime {runtime!r}. Allowed: {allowed_rt}.")

    daemon_url = validate_daemon_url(str(section.get("daemon_url", "")))
    default_user = str(section.get("default_user", DEFAULT_USER)).strip() or DEFAULT_USER
    default_network = (
        str(section.get("default_network", DEFAULT_NETWORK)).strip() or DEFAULT_NETWORK
    )

    return ContainerConfig(
        enabled=True,
        daemon_url=daemon_url,
        runtime=runtime,
        default_user=default_user,
        default_network=default_network,
    )


_FORBIDDEN_HOST_MOUNTS = frozenset({"/", "/etc", "/var/run/docker.sock", "/run/docker.sock"})


def _validate_mount(spec: str, mode: str) -> str:
    parts = spec.split(":")
    if len(parts) != 2:  # noqa: PLR2004
        raise ContainerConfigError(
            f"Invalid {mode} mount {spec!r}: expected HOST_PATH:CONTAINER_PATH"
        )
    host, cont = parts
    if not host or not cont:
        raise ContainerConfigError(
            f"Invalid {mode} mount {spec!r}: host and container paths required"
        )
    if host.rstrip("/") in _FORBIDDEN_HOST_MOUNTS or host == "/":
        raise ContainerConfigError(f"Refusing sensitive host mount path: {host!r}")
    return f"{host}:{cont}:{mode}"


def _validate_user(user: str) -> str:
    cleaned = user.strip()
    uid_part = cleaned.split(":", 1)[0].lower()
    if not cleaned or uid_part in ("0", "root"):
        raise ContainerConfigError(
            f"Refusing root container user {user!r}; specify a non-root UID."
        )
    return cleaned


def build_secure_run_args(config: ContainerConfig, spec: ContainerRunSpec) -> list[str]:
    """Build a hardened, least-privilege ``<runtime> run`` argument vector."""
    if not spec.image.strip():
        raise ContainerConfigError("Container image name must not be empty.")

    user = _validate_user(spec.user)
    args: list[str] = [
        config.runtime,
        "run",
        "--rm",
        "--user",
        user,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--network={spec.network}",
    ]
    if spec.read_only:
        args.append("--read-only")
    if spec.tmpfs:
        args.extend(["--tmpfs", spec.tmpfs])

    for cap in spec.cap_add:
        norm = cap.strip().upper()
        if norm == "ALL":
            raise ContainerConfigError("Refusing --cap-add=ALL; grant only minimal capabilities.")
        args.append(f"--cap-add={norm}")
    for mount in spec.ro_mounts:
        args.extend(["-v", _validate_mount(mount, "ro")])
    for mount in spec.rw_mounts:
        args.extend(["-v", _validate_mount(mount, "rw")])

    args.append(spec.image)
    args.extend(spec.command)
    return args


def build_runtime_env(config: ContainerConfig) -> dict[str, str]:
    """Return environment dictionary setting the daemon URL for *config.runtime*."""
    env = dict(os.environ)
    if config.runtime == "podman":
        env["CONTAINER_HOST"] = config.daemon_url
    else:
        env["DOCKER_HOST"] = config.daemon_url
    return env


def check_environment(config_path: Path = DEFAULT_CONFIG_PATH) -> tuple[bool, list[str]]:
    """Validate config file and check whether the configured client binary is on PATH."""
    messages: list[str] = []
    try:
        cfg = load_container_config(config_path)
    except ContainerConfigError as exc:
        return False, [f"[FAIL] {exc}"]

    messages.append(f"[OK] Config valid: runtime={cfg.runtime}, daemon_url={cfg.daemon_url}")
    binary = shutil.which(cfg.runtime)
    if binary is None:
        messages.append(
            f"[FAIL] {cfg.runtime!r} binary not found on PATH. Enter 'nix develop .#docker' first."
        )
        return False, messages
    messages.append(f"[OK] Client binary available: {binary}")
    return True, messages


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Run hardened, config-gated containers for firmware analysis"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument(
        "--check", action="store_true", help="Validate config and client binary availability"
    )
    parser.add_argument("--dry-run", action="store_true", help="Print command without executing")
    parser.add_argument("--image", default="", help="Container image to execute")
    parser.add_argument("--user", default="", help="Override container UID:GID (default 1000:1000)")
    parser.add_argument("--network", default="", help="Override network mode (default none)")
    parser.add_argument("--ro-mount", action="append", default=[], help="Read-only HOST:CONT mount")
    parser.add_argument(
        "--rw-mount", action="append", default=[], help="Read-write HOST:CONT mount"
    )
    parser.add_argument("--cap-add", action="append", default=[], help="Explicit Linux capability")
    parser.add_argument("cmd", nargs="*", help="Command to execute inside container (after --)")
    args = parser.parse_args(argv)

    if args.check:
        ok, msgs = check_environment(args.config)
        for line in msgs:
            print(line)
        return 0 if ok else 1

    try:
        cfg = load_container_config(args.config)
        spec = ContainerRunSpec(
            image=args.image,
            command=list(args.cmd),
            user=args.user or cfg.default_user,
            network=args.network or cfg.default_network,
            ro_mounts=list(args.ro_mount),
            rw_mounts=list(args.rw_mount),
            cap_add=list(args.cap_add),
        )
        run_args = build_secure_run_args(cfg, spec)
    except ContainerConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    env_var = "CONTAINER_HOST" if cfg.runtime == "podman" else "DOCKER_HOST"
    if args.dry_run:
        print(f"{env_var}={shlex.quote(cfg.daemon_url)} {shlex.join(run_args)}")
        return 0

    if shutil.which(cfg.runtime) is None:
        print(
            f"Error: {cfg.runtime!r} binary not found on PATH. Enter 'nix develop .#docker'.",
            file=sys.stderr,
        )
        return 1

    completed = subprocess.run(run_args, env=build_runtime_env(cfg), check=False)
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main())
