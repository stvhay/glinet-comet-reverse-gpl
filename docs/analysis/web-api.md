# Web API & Authentication Architecture

[← Analysis Reports](SUMMARY.md)

---

Static architectural documentation of the GL.iNet Comet (GL-RM1) KVMD HTTP API, WebSocket events, nginx reverse-proxy routing, and authentication layer, extracted from shipped Python bytecode and nginx configuration files.

**Firmware:** `glkvm-RM1-1.7.2-1128-1764344791.img` <!-- cite: results/binwalk.toml#firmware_file -->
**Source:** [scripts/analyze_web_api.py](../../scripts/analyze_web_api.py) → [results/web_api.toml](../../results/web_api.toml)

---

## Overview

| Metric | Value |
|--------|-------|
| **KVMD API modules** | 25 total (12 upstream PiKVM + 13 GL.iNet custom) <!-- cite: results/web_api.toml#api_module_count, results/web_api.toml#glinet_custom_module_count --> |
| **HTTP endpoints** | 148 total (143 authenticated, 5 unauthenticated) <!-- cite: results/web_api.toml#http_endpoint_count, results/web_api.toml#unauthenticated_endpoint_count --> |
| **WebSocket event types** | 5 (`key`, `mouse_button`, `mouse_move`, `mouse_relative`, `mouse_wheel`) <!-- cite: results/web_api.toml#ws_event_count, results/web_api.toml#ws_events --> |
| **Nginx locations** | 18 configured location blocks <!-- cite: results/web_api.toml#nginx_locations --> |
| **KVMD IPC socket** | `/run/kvmd/kvmd.sock` <!-- cite: results/web_api.toml#kvmd_unix_socket --> |
| **Auth subrequest** | `auth_request /auth_check` <!-- cite: results/web_api.toml#nginx_auth_subrequest --> |

---

## Upstream PiKVM vs GL.iNet Extensions

KVMD on the Comet extends upstream PiKVM (`atx`, `auth`, `export`, `hid`, `info`, `log`, `msd`, `redfish`, `streamer`, `switch`, `ugpio`, `wol`) with 13 GL.iNet-specific API modules <!-- cite: results/web_api.toml#api_modules, results/web_api.toml#glinet_custom_modules -->:

| Module | Category | Primary Responsibility |
|--------|----------|------------------------|
| `astrowarp` | GL.iNet custom | GL.iNet AstroWarp cloud remote access binding & status <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `cloudflare` | GL.iNet custom | Cloudflare Tunnel token configuration and daemon lifecycle <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `fingerbot` | GL.iNet custom | BLE Fingerbot dongle control and firmware upload/upgrade <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `init` | GL.iNet custom | First-time device initialization and password management <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `modem` | GL.iNet custom | Cellular modem AT commands, SIM settings, and PIN entry <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `repeater` | GL.iNet custom | Wi-Fi client/repeater scanning and saved AP management <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `rndis` | GL.iNet custom | USB RNDIS network gadget start/stop/status <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `system` | GL.iNet custom | Hostname, network config, SSH keys, SSL certs, time, parameters <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `tailscale` | GL.iNet custom | Tailscale VPN authentication, config, and lifecycle <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `turn` | GL.iNet custom | WebRTC TURN relay server configuration <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `twofa` | GL.iNet custom | TOTP 2FA enrollment, verification, and deletion (`/2fa/*`) <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `upgrade` | GL.iNet custom | OTA firmware comparison, download, upload, EDID, reboot, factory reset <!-- cite: results/web_api.toml#glinet_custom_modules --> |
| `zerotier` | GL.iNet custom | ZeroTier VPN network token and daemon control <!-- cite: results/web_api.toml#glinet_custom_modules --> |

---

## Authentication & Request Routing Architecture

### Nginx Reverse Proxy

Nginx serves the web frontend and proxies API traffic to KVMD over the local UNIX domain socket `/run/kvmd/kvmd.sock` <!-- cite: results/web_api.toml#kvmd_unix_socket -->. Configured nginx locations are <!-- cite: results/web_api.toml#nginx_locations -->:

- **Static / UI:** `/`, `/favicon.ico`, `/login`, `/robots.txt`, `/share`, `/share/css/user.css`
- **API & WebSockets:** `/api`, `/api/ws`, `/redfish`, `/streamer`
- **Specialized upload/stream paths:** `/api/fingerbot/upload`, `/api/hid/print`, `/api/log`, `/api/msd/read`, `/api/msd/write`, `/api/msd/write_remote`, `/api/upgrade/upload`
- **Internal auth check:** `/auth_check` (invoked via nginx `auth_request /auth_check` to validate sessions before proxying protected resources such as `/streamer`) <!-- cite: results/web_api.toml#nginx_auth_subrequest -->

### Authentication Mechanisms

Static analysis of `kvmd/apps/kvmd/auth.pyc` and nginx configuration identifies 5 authentication and access-control mechanisms <!-- cite: results/web_api.toml#auth_mechanisms -->:

1. **Password / htpasswd verification (`htpasswd_basic_and_form`):** Supports HTTP Basic credentials and form/JSON login against KVMD's user credential store <!-- cite: results/web_api.toml#auth_mechanisms -->.
2. **Session cookie tokens (`session_cookie_token`):** Successful `POST /auth/login` issues a session token validated on subsequent requests and via `/auth/check` <!-- cite: results/web_api.toml#auth_mechanisms -->.
3. **TOTP 2FA (`totp_2fa`):** Optional time-based one-time password stored at `/etc/kvmd/user/totp.secret` and managed through `/2fa/*` endpoints <!-- cite: results/web_api.toml#auth_mechanisms, results/web_api.toml#totp_secret_path -->.
4. **IP-based login rate limiting (`ip_rate_limiting`):** Tracks client IPs from `X-Forwarded-For` and `X-Real-IP` headers, exposing status and unlock controls at `/auth/rate_limit_status`, `/auth/locked_clients`, and `/auth/unlock_client` <!-- cite: results/web_api.toml#auth_mechanisms, results/web_api.toml#rate_limit_headers -->.
5. **UNIX socket peer credential self-auth (`unix_socket_selfauth`):** Local processes connecting to `/run/kvmd/kvmd.sock` can authenticate via UNIX socket peer credentials on endpoints where `allow_usc = true` <!-- cite: results/web_api.toml#auth_mechanisms, results/web_api.toml#kvmd_unix_socket -->.

### Unauthenticated Endpoints

Exactly 5 HTTP endpoints are declared with `auth_required = false` <!-- cite: results/web_api.toml#unauthenticated_endpoint_count, results/web_api.toml#unauthenticated_endpoints -->:

| Method | Path | Module | Purpose |
|--------|------|--------|---------|
| `GET` | `/2fa/is_enabled` | `twofa` | Query whether TOTP 2FA is active before login |
| `GET` | `/init/init` | `init` | One-time first-boot device password initialization |
| `GET` | `/init/is_inited` | `init` | Check whether first-boot initialization is complete |
| `GET` | `/redfish/v1` | `redfish` | Redfish service root discovery document |
| `POST` | `/auth/login` | `auth` | Establish an authenticated KVMD session |

---

## WebSocket Interface

Real-time KVM state and low-latency HID input run over the nginx `/api/ws` location <!-- cite: results/web_api.toml#nginx_locations -->. KVMD registers 5 `@exposed_ws` client-to-server event handlers in `hid.pyc` <!-- cite: results/web_api.toml#ws_event_count, results/web_api.toml#ws_events -->:

| Event Type | Module | Function |
|------------|--------|----------|
| `key` | `hid` | Keyboard key press/release events |
| `mouse_button` | `hid` | Pointer button press/release events |
| `mouse_move` | `hid` | Absolute pointer positioning (`0..32767`) |
| `mouse_relative` | `hid` | Relative pointer delta movement |
| `mouse_wheel` | `hid` | Vertical/horizontal scroll wheel deltas |

---

## Complete HTTP Endpoint Inventory (148 Endpoints)

All routes are served under the `/api` nginx prefix (except `/redfish/*`, which is routed under `/redfish`) <!-- cite: results/web_api.toml#http_endpoint_count, results/web_api.toml#http_endpoints, results/web_api.toml#nginx_locations -->.

| Module | Endpoints (`METHOD /path` — `*` indicates `auth_required=false`, `†` indicates `allow_usc=false`) |
|--------|--------------------------------------------------------------------------------------------------|
| `astrowarp` (6) | `GET /astrowarp/enable`, `GET /astrowarp/get_bind_link`, `GET /astrowarp/get_dynamic_code`, `GET /astrowarp/show`, `GET /astrowarp/status`, `POST /astrowarp/unbind` |
| `atx` (3) | `GET /atx`, `POST /atx/click`, `POST /atx/power` |
| `auth` (6) | `GET /auth/check`†, `GET /auth/locked_clients`, `POST /auth/login`*†, `POST /auth/logout`†, `GET /auth/rate_limit_status`, `POST /auth/unlock_client` |
| `cloudflare` (4) | `POST /cloudflare/set_token`, `POST /cloudflare/start`, `GET /cloudflare/status`, `POST /cloudflare/stop` |
| `export` (1) | `GET /export/prometheus/metrics` |
| `fingerbot` (8) | `GET /fingerbot/battery`, `GET /fingerbot/click`, `GET /fingerbot/exist`, `GET /fingerbot/local_version`, `GET /fingerbot/pull`, `GET /fingerbot/push`, `POST /fingerbot/upgrade`, `POST /fingerbot/upload` |
| `hid` (12) | `GET /hid`, `POST /hid/events/send_key`, `POST /hid/events/send_mouse_button`, `POST /hid/events/send_mouse_move`, `POST /hid/events/send_mouse_relative`, `POST /hid/events/send_mouse_wheel`, `POST /hid/events/send_shortcut`, `GET /hid/keymaps`, `POST /hid/print`, `POST /hid/reset`, `POST /hid/set_connected`, `POST /hid/set_params` |
| `info` (1) | `GET /info` |
| `init` (3) | `POST /init/change_password`, `GET /init/init`*, `GET /init/is_inited`* |
| `log` (1) | `GET /log` |
| `modem` (6) | `POST /modem/at`, `POST /modem/enable`, `GET /modem/get_status`, `POST /modem/input_pin_code`, `GET /modem/sim_setting`, `POST /modem/sim_setting` |
| `msd` (12) | `GET /msd`, `GET /msd/partition_connect`, `GET /msd/partition_disconnect`, `GET /msd/partition_format`, `GET /msd/partition_show`, `GET /msd/read`, `POST /msd/remove`, `POST /msd/reset`, `POST /msd/set_connected`, `POST /msd/set_params`, `POST /msd/write`, `POST /msd/write_remote` |
| `redfish` (5) | `GET /redfish/v1`*, `GET /redfish/v1/Systems`, `GET /redfish/v1/Systems/0`, `PATCH /redfish/v1/Systems/0`, `POST /redfish/v1/Systems/0/Actions/ComputerSystem.Reset` |
| `repeater` (6) | `POST /repeater/connect`, `POST /repeater/disconnect`, `GET /repeater/get_saved_ap_list`, `GET /repeater/get_status`, `POST /repeater/remove_saved_ap`, `GET /repeater/scan` |
| `rndis` (3) | `POST /rndis/start`, `GET /rndis/status`, `POST /rndis/stop` |
| `streamer` (4) | `GET /streamer`, `GET /streamer/ocr`, `DELETE /streamer/snapshot`, `GET /streamer/snapshot` |
| `switch` (13) | `GET /switch`, `POST /switch/atx/click`, `POST /switch/atx/power`, `POST /switch/edids/change`, `POST /switch/edids/create`, `POST /switch/edids/remove`, `POST /switch/reset`, `POST /switch/set_active`, `POST /switch/set_active_next`, `POST /switch/set_active_prev`, `POST /switch/set_beacon`, `POST /switch/set_colors`, `POST /switch/set_port_params` |
| `system` (14) | `GET /system/get_config`, `GET /system/get_hostname`, `GET /system/get_network_config`, `GET /system/get_param`, `POST /system/set_config`, `POST /system/set_hostname`, `POST /system/set_network_config`, `POST /system/set_param`, `GET /system/ssh_key`, `POST /system/ssh_key`, `GET /system/ssl_cert`, `POST /system/ssl_cert`, `GET /system/time`, `POST /system/time` |
| `tailscale` (8) | `GET /tailscale/config`, `POST /tailscale/config`, `GET /tailscale/login_status`, `GET /tailscale/login_url`, `POST /tailscale/logout`, `POST /tailscale/start`, `GET /tailscale/status`, `POST /tailscale/stop` |
| `turn` (1) | `GET /turn/get_turn` |
| `twofa` (6) | `GET /2fa/create`, `GET /2fa/delete`, `GET /2fa/init`, `GET /2fa/is_enabled`*, `GET /2fa/show`, `GET /2fa/verify` |
| `ugpio` (3) | `GET /gpio`, `POST /gpio/pulse`, `POST /gpio/switch` |
| `upgrade` (13) | `GET /upgrade/compare`, `GET /upgrade/download`, `GET /upgrade/download_cancel`, `GET /upgrade/download_info`, `POST /upgrade/edid`, `GET /upgrade/get_edid`, `GET /upgrade/log`, `GET /upgrade/reboot`, `GET /upgrade/reset_default`, `POST /upgrade/start`, `GET /upgrade/status`, `POST /upgrade/upload`, `GET /upgrade/version` |
| `wol` (5) | `POST /wol/add`, `GET /wol/list`, `POST /wol/remove`, `GET /wol/scan`, `POST /wol/wake` |
| `zerotier` (4) | `POST /zerotier/set_token`, `POST /zerotier/start`, `GET /zerotier/status`, `POST /zerotier/stop` |

---

## Defensive Architectural Observations

Static inspection of the API surface highlights several architectural practices worth noting for operators and clean-room implementers:

1. **First-boot initialization exposure:** `GET /init/init` is unauthenticated prior to device setup <!-- cite: results/web_api.toml#unauthenticated_endpoints -->. Operators should perform initial setup on a trusted local network segment before exposing the management interface.
2. **State-changing `GET` endpoints:** Several GL.iNet custom modules expose state-mutating actions over `GET` rather than `POST` (for example `/2fa/delete`, `/msd/partition_format`, `/upgrade/reboot`, `/upgrade/reset_default`, and `/fingerbot/click`) <!-- cite: results/web_api.toml#http_endpoints -->. Clean-room implementations should restrict mutating operations to `POST`/`DELETE` with CSRF protection.
3. **Proxy header trust boundary:** Login rate limiting consults `X-Forwarded-For` and `X-Real-IP` <!-- cite: results/web_api.toml#rate_limit_headers -->. Deployments behind reverse proxies should ensure nginx overwrites client-supplied forwarding headers with the true peer address so rate limits cannot be bypassed or misattributed.
4. **Upstream PiKVM interoperability:** Because all core KVM endpoints (`/hid`, `/atx`, `/msd`, `/streamer`, `/info`, `/redfish`, `/api/ws`) preserve PiKVM's routes, existing PiKVM automation clients and Home Assistant integrations are largely compatible out of the box <!-- cite: results/web_api.toml#http_endpoints, results/web_api.toml#ws_events -->.

---

## Verification

Reproduce all findings in this document:

```bash
nix develop --command uv run python3 scripts/analyze_web_api.py --write
```
