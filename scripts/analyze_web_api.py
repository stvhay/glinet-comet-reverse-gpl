#!/usr/bin/env python3
"""Analyze GL.iNet Comet (GL-RM1) KVMD Web API, WebSockets, and authentication.

Statically extracts all HTTP routes, HTTP methods, unauthenticated endpoints
(``auth_required=False``), WebSocket event handlers (``@exposed_ws``), nginx
reverse-proxy routes, and authentication/rate-limiting mechanisms directly from
the shipped KVMD Python 3.12 bytecode and nginx configuration files.

Usage:
    uv run python3 scripts/analyze_web_api.py [--rootfs PATH] [--write]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import tomlkit

sys.path.insert(0, str(Path(__file__).parent))

from lib.pyc_reader import (
    OP_CALL,
    OP_KW_NAMES,
    OP_LOAD_CONST,
    OP_LOAD_GLOBAL,
    OP_LOAD_NAME,
    OP_MAKE_FUNCTION,
    OP_PUSH_NULL,
    PycCode,
    decode_py312_instructions,
    read_pyc,
    walk_pyc_codes,
)

DEFAULT_RESULTS_PATH = Path("results/web_api.toml")
DEFAULT_WORK_ROOT = Path("/tmp/fw_analysis")
_NGINX_LOCATION_RE = re.compile(r"^\s*location\s+(?:(?:=|\^~|~\*?)\s+)?(\S+)\s*\{", re.MULTILINE)


@dataclass(frozen=True)
class HttpEndpoint:
    """Extracted KVMD HTTP API route from `@exposed_http` decorator bytecode."""

    module: str
    method: str
    path: str
    auth_required: bool
    allow_usc: bool


@dataclass(frozen=True)
class WsEventHandler:
    """Extracted KVMD WebSocket event from `@exposed_ws` decorator bytecode."""

    module: str
    event_type: str


@dataclass
class WebApiAnalysis:
    """Structured static audit of KVMD Web API, WebSockets, and authentication."""

    api_modules: list[str] = field(default_factory=list)
    http_endpoints: list[HttpEndpoint] = field(default_factory=list)
    unauthenticated_endpoints: list[str] = field(default_factory=list)
    ws_events: list[WsEventHandler] = field(default_factory=list)
    nginx_locations: list[str] = field(default_factory=list)
    nginx_auth_subrequest: str = ""
    auth_mechanisms: list[str] = field(default_factory=list)
    totp_secret_path: str = ""
    kvmd_unix_socket: str = ""
    rate_limit_headers: list[str] = field(default_factory=list)
    glinet_custom_modules: list[str] = field(default_factory=list)


_UPSTREAM_PIKVM_MODULES = frozenset(
    {
        "atx",
        "auth",
        "export",
        "hid",
        "info",
        "log",
        "msd",
        "redfish",
        "streamer",
        "switch",
        "ugpio",
        "wol",
    }
)


def find_default_rootfs(search_root: Path = DEFAULT_WORK_ROOT) -> Path:
    """Locate extracted squashfs-root directory under *search_root*."""
    for candidate in sorted(search_root.rglob("squashfs-root")):
        if candidate.is_dir() and (candidate / "etc").is_dir():
            return candidate
    raise FileNotFoundError(
        f"Could not locate extracted squashfs-root under {search_root}. "
        "Run ./scripts/analyze.sh first or pass --rootfs."
    )


def _record_decorator_call(
    fn: Any,
    args: list[Any],
    kw_names: tuple[str, ...],
    module_name: str,
    http_list: list[HttpEndpoint],
    ws_list: list[WsEventHandler],
) -> None:
    """Record an `@exposed_http` or `@exposed_ws` call if *fn* matches."""
    if not (isinstance(fn, tuple) and len(fn) >= 2):  # noqa: PLR2004
        return
    fn_name = fn[1]
    pos_count = len(args) - len(kw_names)
    pos_args = args[:pos_count]
    kwargs = dict(zip(kw_names, args[pos_count:], strict=False))
    if (
        fn_name == "exposed_http"
        and len(pos_args) >= 2  # noqa: PLR2004
        and isinstance(pos_args[0], str)
        and isinstance(pos_args[1], str)
    ):
        http_list.append(
            HttpEndpoint(
                module=module_name,
                method=pos_args[0].upper(),
                path=pos_args[1],
                auth_required=bool(kwargs.get("auth_required", True)),
                allow_usc=bool(kwargs.get("allow_usc", True)),
            )
        )
    elif fn_name == "exposed_ws" and len(pos_args) >= 1 and isinstance(pos_args[0], str):
        ws_list.append(WsEventHandler(module=module_name, event_type=pos_args[0]))


def _extract_decorators_from_code(
    code: PycCode,
    module_name: str,
) -> tuple[list[HttpEndpoint], list[WsEventHandler]]:
    """Decode `@exposed_http` and `@exposed_ws` calls inside *code*."""
    http_list: list[HttpEndpoint] = []
    ws_list: list[WsEventHandler] = []
    stack: list[Any] = []
    kw_names: tuple[str, ...] = ()

    for _off, op, arg in decode_py312_instructions(code.code):
        if op == OP_PUSH_NULL:
            stack.append(None)
        elif op == OP_LOAD_CONST:
            stack.append(code.consts[arg])
        elif op == OP_LOAD_NAME:
            stack.append(("NAME", code.names[arg]))
        elif op == OP_LOAD_GLOBAL:
            if arg & 1:
                stack.append(None)
            stack.append(("GLOBAL", code.names[arg >> 1]))
        elif op == OP_KW_NAMES:
            raw_kw = code.consts[arg]
            kw_names = tuple(str(k) for k in raw_kw) if isinstance(raw_kw, tuple) else ()
        elif op == OP_CALL:
            args = stack[-arg:] if arg else []
            if arg:
                del stack[-arg:]
            fn = stack.pop() if stack else None
            if stack and stack[-1] is None:
                stack.pop()
            _record_decorator_call(fn, args, kw_names, module_name, http_list, ws_list)
            kw_names = ()
            stack.append(("RESULT", fn))
        elif op == OP_MAKE_FUNCTION:
            if stack:
                stack.pop()
            stack.append(("FUNC",))

    return http_list, ws_list


def extract_api_file(pyc_path: Path) -> tuple[list[HttpEndpoint], list[WsEventHandler]]:
    """Extract all HTTP endpoints and WebSocket events from a KVMD API `.pyc` file."""
    mod = read_pyc(pyc_path)
    http_all: list[HttpEndpoint] = []
    ws_all: list[WsEventHandler] = []
    for code in walk_pyc_codes(mod):
        h, w = _extract_decorators_from_code(code, pyc_path.stem)
        http_all.extend(h)
        ws_all.extend(w)
    return http_all, ws_all


def _scan_auth_pyc(auth_pyc: Path, mechanisms: set[str], rate_headers: set[str]) -> None:
    """Scan kvmd/apps/kvmd/auth.pyc for auth mechanisms and rate-limit headers."""
    if not auth_pyc.exists():
        return
    marker_map = {
        "TOTP": "totp_2fa",
        "Selfauth UNIX socket": "unix_socket_selfauth",
        "Login rate limiting": "ip_rate_limiting",
    }
    mod = read_pyc(auth_pyc)
    for code in walk_pyc_codes(mod):
        if code.name == "login":
            mechanisms.add("session_cookie_token")
        for const in code.consts:
            if not isinstance(const, str):
                continue
            for needle, mech in marker_map.items():
                if needle in const:
                    mechanisms.add(mech)
            if const in ("X-Real-IP", "X-Forwarded-For"):
                rate_headers.add(const)


def _scan_apps_init_pyc(
    init_pyc: Path,
    mechanisms: set[str],
    analysis: WebApiAnalysis,
) -> None:
    """Scan kvmd/apps/__init__.pyc for htpasswd, TOTP secret, and UNIX socket paths."""
    if not init_pyc.exists():
        return
    mod = read_pyc(init_pyc)
    for code in walk_pyc_codes(mod):
        for const in code.consts:
            if not isinstance(const, str):
                continue
            if const == "htpasswd":
                mechanisms.add("htpasswd_basic_and_form")
            elif const.endswith("totp.secret"):
                analysis.totp_secret_path = const
            elif const.endswith("kvmd.sock"):
                analysis.kvmd_unix_socket = const


def _extract_auth_details(kvmd_dir: Path, analysis: WebApiAnalysis) -> None:
    """Extract authentication mechanisms, TOTP path, and rate-limit headers."""
    mechanisms: set[str] = set()
    rate_headers: set[str] = set()

    _scan_auth_pyc(kvmd_dir / "apps" / "kvmd" / "auth.pyc", mechanisms, rate_headers)
    _scan_apps_init_pyc(kvmd_dir / "apps" / "__init__.pyc", mechanisms, analysis)

    analysis.auth_mechanisms = sorted(mechanisms)
    analysis.rate_limit_headers = sorted(rate_headers)


def _extract_nginx_routes(rootfs: Path, analysis: WebApiAnalysis) -> None:
    """Extract nginx proxy location routes and auth_request config."""
    gl_conf = rootfs / "etc" / "kvmd" / "nginx" / "gl.ctx-server.conf"
    if not gl_conf.exists():
        gl_conf = rootfs / "etc" / "kvmd" / "nginx" / "kvmd.ctx-server.conf"
    if not gl_conf.exists():
        return
    text = gl_conf.read_text(encoding="utf-8", errors="ignore")
    locations = sorted(
        {m.group(1) for m in _NGINX_LOCATION_RE.finditer(text) if m.group(1).startswith("/")}
    )
    analysis.nginx_locations = locations
    if m := re.search(r"auth_request\s+(/\S+);", text):
        analysis.nginx_auth_subrequest = m.group(1)


def analyze_web_api(rootfs: Path) -> WebApiAnalysis:
    """Run complete static Web API & authentication analysis against *rootfs*."""
    analysis = WebApiAnalysis()
    kvmd_dir = rootfs / "usr" / "lib" / "python3.12" / "site-packages" / "kvmd"
    api_dir = kvmd_dir / "apps" / "kvmd" / "api"

    if api_dir.exists():
        for pyc_path in sorted(api_dir.glob("*.pyc")):
            if pyc_path.stem == "__init__":
                continue
            analysis.api_modules.append(pyc_path.stem)
            if pyc_path.stem not in _UPSTREAM_PIKVM_MODULES:
                analysis.glinet_custom_modules.append(pyc_path.stem)
            http_eps, ws_evs = extract_api_file(pyc_path)
            analysis.http_endpoints.extend(http_eps)
            analysis.ws_events.extend(ws_evs)

    analysis.http_endpoints.sort(key=lambda e: (e.path, e.method, e.module))
    analysis.ws_events.sort(key=lambda w: (w.event_type, w.module))
    analysis.unauthenticated_endpoints = sorted(
        f"{e.method} {e.path}" for e in analysis.http_endpoints if not e.auth_required
    )

    if kvmd_dir.exists():
        _extract_auth_details(kvmd_dir, analysis)
    _extract_nginx_routes(rootfs, analysis)

    return analysis


def build_toml(analysis: WebApiAnalysis) -> str:
    """Serialize WebApiAnalysis to deterministic TOML with source metadata."""
    src = "web_api"
    method = "uv run python3 scripts/analyze_web_api.py --write"

    doc = tomlkit.document()
    doc.add(tomlkit.comment("GL.iNet Comet (GL-RM1) KVMD Web API & Authentication Static Analysis"))
    doc.add(tomlkit.comment(f"Method: {method}"))
    doc.add(tomlkit.nl())

    scalars: list[tuple[str, Any]] = [
        ("api_module_count", len(analysis.api_modules)),
        ("api_modules", analysis.api_modules),
        ("glinet_custom_module_count", len(analysis.glinet_custom_modules)),
        ("glinet_custom_modules", analysis.glinet_custom_modules),
        ("http_endpoint_count", len(analysis.http_endpoints)),
        ("unauthenticated_endpoint_count", len(analysis.unauthenticated_endpoints)),
        ("unauthenticated_endpoints", analysis.unauthenticated_endpoints),
        ("ws_event_count", len(analysis.ws_events)),
        ("nginx_auth_subrequest", analysis.nginx_auth_subrequest),
        ("nginx_locations", analysis.nginx_locations),
        ("auth_mechanisms", analysis.auth_mechanisms),
        ("totp_secret_path", analysis.totp_secret_path),
        ("kvmd_unix_socket", analysis.kvmd_unix_socket),
        ("rate_limit_headers", analysis.rate_limit_headers),
    ]
    for key, val in scalars:
        doc[key] = val
        doc[f"{key}_source"] = src
        doc[f"{key}_method"] = method

    doc.add(tomlkit.nl())
    http_aot = tomlkit.aot()
    for ep in analysis.http_endpoints:
        tbl = tomlkit.table()
        tbl["module"] = ep.module
        tbl["method"] = ep.method
        tbl["path"] = ep.path
        tbl["auth_required"] = ep.auth_required
        tbl["allow_usc"] = ep.allow_usc
        http_aot.append(tbl)
    doc["http_endpoints"] = http_aot

    doc.add(tomlkit.nl())
    ws_aot = tomlkit.aot()
    for ws in analysis.ws_events:
        tbl = tomlkit.table()
        tbl["module"] = ws.module
        tbl["event_type"] = ws.event_type
        ws_aot.append(tbl)
    doc["ws_events"] = ws_aot

    result: str = tomlkit.dumps(doc)
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Analyze GL-RM1 KVMD Web API and auth")
    parser.add_argument("--rootfs", type=Path, default=None, help="Path to extracted squashfs-root")
    parser.add_argument("--write", action="store_true", help="Write results/web_api.toml")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH, help="Output TOML")
    parser.add_argument("--format", choices=("toml", "json"), default="toml")
    args = parser.parse_args(argv)

    rootfs = args.rootfs if args.rootfs is not None else find_default_rootfs()
    analysis = analyze_web_api(rootfs)

    if args.format == "json":
        print(json.dumps(asdict(analysis), indent=2))
        return 0

    toml_text = build_toml(analysis)
    if args.write:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(toml_text, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(toml_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
