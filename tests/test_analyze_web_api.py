"""Tests for scripts/analyze_web_api.py."""

from __future__ import annotations

import json
from pathlib import Path

import analyze_web_api as mod
import pytest
import tomlkit
from lib.pyc_reader import (
    OP_CALL,
    OP_KW_NAMES,
    OP_LOAD_CONST,
    OP_LOAD_GLOBAL,
    OP_LOAD_NAME,
    OP_MAKE_FUNCTION,
    OP_PUSH_NULL,
    PycCode,
)

from tests._pyc_helpers import write_synthetic_pyc as _write_pyc


def _build_synthetic_rootfs(root: Path) -> Path:
    kvmd_pkg = root / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    api_dir = kvmd_pkg / "apps" / "kvmd" / "api"

    # __init__.pyc should be ignored
    _write_pyc(
        api_dir / "__init__.pyc", PycCode("<module>", "<module>", "__init__.py", b"", (), (), ())
    )

    # auth.pyc with POST /auth/login (auth_required=False, allow_usc=False) and GET /auth/check
    auth_cls_code = bytes(
        [
            # @exposed_http("POST", "/auth/login", auth_required=False, allow_usc=False)
            OP_PUSH_NULL,
            0,
            OP_LOAD_NAME,
            0,  # exposed_http
            OP_LOAD_CONST,
            0,  # "POST"
            OP_LOAD_CONST,
            1,  # "/auth/login"
            OP_LOAD_CONST,
            2,  # False
            OP_LOAD_CONST,
            2,  # False
            OP_KW_NAMES,
            3,  # ("auth_required", "allow_usc")
            OP_CALL,
            4,
            OP_LOAD_CONST,
            4,
            OP_MAKE_FUNCTION,
            0,
            OP_CALL,
            1,
            # @exposed_http("GET", "/auth/check")
            OP_PUSH_NULL,
            0,
            OP_LOAD_GLOBAL,
            0,  # exposed_http (index 0 << 1)
            OP_LOAD_CONST,
            5,  # "GET"
            OP_LOAD_CONST,
            6,  # "/auth/check"
            OP_CALL,
            2,
        ]
    )
    auth_cls = PycCode(
        name="AuthApi",
        qualname="AuthApi",
        filename="auth.py",
        code=auth_cls_code,
        consts=(
            "POST",
            "/auth/login",
            False,
            ("auth_required", "allow_usc"),
            None,
            "GET",
            "/auth/check",
        ),
        names=("exposed_http",),
        varnames=(),
    )
    _write_pyc(
        api_dir / "auth.pyc",
        PycCode("<module>", "<module>", "auth.py", b"", (auth_cls,), (), ()),
    )

    # hid.pyc with @exposed_ws("key")
    hid_code = bytes(
        [
            OP_PUSH_NULL,
            0,
            OP_LOAD_NAME,
            0,  # exposed_ws
            OP_LOAD_CONST,
            0,  # "key"
            OP_CALL,
            1,
        ]
    )
    _write_pyc(
        api_dir / "hid.pyc",
        PycCode("<module>", "<module>", "hid.py", hid_code, ("key",), ("exposed_ws",), ()),
    )

    # GL.iNet custom module: init.pyc with GET /init/init (auth_required=False)
    init_code = bytes(
        [
            OP_PUSH_NULL,
            0,
            OP_LOAD_NAME,
            0,
            OP_LOAD_CONST,
            0,
            OP_LOAD_CONST,
            1,
            OP_LOAD_CONST,
            2,
            OP_KW_NAMES,
            3,
            OP_CALL,
            3,
        ]
    )
    _write_pyc(
        api_dir / "init.pyc",
        PycCode(
            "<module>",
            "<module>",
            "init.py",
            init_code,
            ("GET", "/init/init", False, ("auth_required",)),
            ("exposed_http",),
            (),
        ),
    )

    # kvmd/apps/kvmd/auth.pyc (AuthManager)
    login_fn = PycCode(
        name="login",
        qualname="AuthManager.login",
        filename="auth.py",
        code=b"",
        consts=(
            "TOTP enabled",
            "Selfauth UNIX socket ready",
            "Login rate limiting active",
            "X-Real-IP",
            "X-Forwarded-For",
        ),
        names=(),
        varnames=(),
    )
    _write_pyc(
        kvmd_pkg / "apps" / "kvmd" / "auth.pyc",
        PycCode("<module>", "<module>", "auth.py", b"", (login_fn,), (), ()),
    )

    # kvmd/apps/__init__.pyc
    _write_pyc(
        kvmd_pkg / "apps" / "__init__.pyc",
        PycCode(
            "<module>",
            "<module>",
            "__init__.py",
            b"",
            ("htpasswd", "/etc/kvmd/user/totp.secret", "/run/kvmd/kvmd.sock"),
            (),
            (),
        ),
    )

    # nginx config
    nginx_dir = root / "etc" / "kvmd" / "nginx"
    nginx_dir.mkdir(parents=True)
    (nginx_dir / "gl.ctx-server.conf").write_text(
        "location = /auth_check {\n  proxy_pass http://kvmd/auth/check;\n}\n"
        "location /api/ws {\n  auth_request /auth_check;\n}\n"
        "location /api {\n  proxy_pass http://kvmd;\n}\n",
        encoding="utf-8",
    )
    return root


def test_analyze_web_api_full_extraction(tmp_path: Path) -> None:
    """analyze_web_api should extract HTTP routes, WS events, auth, and nginx routes."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    res = mod.analyze_web_api(rootfs)

    assert res.api_modules == ["auth", "hid", "init"]
    assert res.glinet_custom_modules == ["init"]
    assert len(res.http_endpoints) == 3
    assert res.unauthenticated_endpoints == ["GET /init/init", "POST /auth/login"]
    assert [(w.module, w.event_type) for w in res.ws_events] == [("hid", "key")]
    assert res.nginx_auth_subrequest == "/auth_check"
    assert res.nginx_locations == ["/api", "/api/ws", "/auth_check"]
    assert res.totp_secret_path == "/etc/kvmd/user/totp.secret"
    assert res.kvmd_unix_socket == "/run/kvmd/kvmd.sock"
    assert res.rate_limit_headers == ["X-Forwarded-For", "X-Real-IP"]
    assert res.auth_mechanisms == [
        "htpasswd_basic_and_form",
        "ip_rate_limiting",
        "session_cookie_token",
        "totp_2fa",
        "unix_socket_selfauth",
    ]


def test_nginx_fallback_to_kvmd_ctx_server_conf(tmp_path: Path) -> None:
    """Should fall back to kvmd.ctx-server.conf when gl.ctx-server.conf is absent."""
    rootfs = tmp_path / "squashfs-root"
    nginx_dir = rootfs / "etc" / "kvmd" / "nginx"
    nginx_dir.mkdir(parents=True)
    (nginx_dir / "kvmd.ctx-server.conf").write_text(
        "location /streamer {\n  auth_request /auth_check;\n}\n",
        encoding="utf-8",
    )
    res = mod.analyze_web_api(rootfs)
    assert res.nginx_locations == ["/streamer"]
    assert res.nginx_auth_subrequest == "/auth_check"


def test_build_toml_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """build_toml should be deterministic and CLI should write TOML and JSON."""
    rootfs = _build_synthetic_rootfs(tmp_path / "squashfs-root")
    analysis = mod.analyze_web_api(rootfs)
    t1 = mod.build_toml(analysis)
    t2 = mod.build_toml(analysis)
    assert t1 == t2

    parsed = tomlkit.loads(t1)
    assert parsed["http_endpoint_count"] == 3
    assert parsed["unauthenticated_endpoint_count"] == 2
    assert parsed["ws_event_count"] == 1

    out_path = tmp_path / "web_api.toml"
    assert mod.main(["--rootfs", str(rootfs), "--write", "--output", str(out_path)]) == 0
    assert out_path.exists()

    assert mod.main(["--rootfs", str(rootfs), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["api_modules"] == ["auth", "hid", "init"]


def test_find_default_rootfs(tmp_path: Path) -> None:
    """find_default_rootfs should raise when missing and locate when present."""
    with pytest.raises(FileNotFoundError):
        mod.find_default_rootfs(tmp_path)
    rootfs = tmp_path / "x" / "squashfs-root"
    (rootfs / "etc").mkdir(parents=True)
    assert mod.find_default_rootfs(tmp_path) == rootfs
