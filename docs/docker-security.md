# Container & Docker Security Guide

Optional container access enables isolated firmware extraction, multi-distribution script verification, sandboxing untrusted extracted artifacts, and replicating vendor SDK build environments without polluting the host Nix environment.

> **Security Principle:** Container access is **opt-in and disabled by default**. Least-privilege, non-root, read-only, network-isolated execution is the default; elevated capabilities are the documented exception.

---

## 1. Enabling Container Access (Opt-In)

1. **Enter the optional Nix Docker shell** (the default `nix develop` shell intentionally omits `docker-client`):

   ```bash
   nix develop .#docker
   ```

2. **Create your local gitignored configuration** from [containers/docker-config.toml.example](../containers/docker-config.toml.example):

   ```bash
   cp containers/docker-config.toml.example .claude/docker-config.toml
   ```

3. **Verify configuration and client availability:**

   ```bash
   uv run python3 scripts/container_run.py --check
   ```

### Configuration Schema

| Key | Required | Values / Notes |
|-----|----------|----------------|
| `enabled` | Yes | Must be `true` to permit execution |
| `daemon_url` | Yes | `unix://...`, `tcp://host:port`, or `ssh://user@host` |
| `runtime` | No | `docker` (default) or `podman` (pluggable rootless alternative) |
| `default_user` | No | Default `1000:1000` (non-root UID:GID) |
| `default_network` | No | Default `none` (no network interfaces) |

- `.claude/docker-config.toml` is ignored by `.gitignore` (`.claude/*`) so daemon URLs and host endpoints are **never committed to version control**.
- `scripts/container_run.py` rejects embedded credentials in `daemon_url` (for example `tcp://user:pass@host`). For remote daemons, prefer `ssh://user@host` with SSH keys or TLS mutual authentication (`DOCKER_TLS_VERIFY=1` + `DOCKER_CERT_PATH`).

---

## 2. Default Hardened Container Profile

Every container launched via [scripts/container_run.py](../scripts/container_run.py) applies the following controls by default:

| Control | Flag | Purpose |
|---------|------|---------|
| Ephemeral lifecycle | `--rm` | Removes container state immediately on exit |
| Non-root user | `--user 1000:1000` | Prevents root UID inside container namespace |
| Drop all capabilities | `--cap-drop=ALL` | Removes all Linux kernel capabilities |
| Block privilege escalation | `--security-opt=no-new-privileges` | Prevents setuid/setgid or file-capability escalation |
| Immutable rootfs | `--read-only` | Prevents persistence or tampering inside container image |
| Bounded scratch space | `--tmpfs /tmp:rw,noexec,nosuid,size=256m` | Writable scratch directory with execution disabled |
| Network isolation | `--network=none` | Disables all outbound/inbound networking unless explicitly needed |

---

## 3. Risks of `--privileged` and Daemon Root Access

- **Docker daemon runs as root** on standard installations: anyone who can talk to the Docker socket can mount the host filesystem and gain host root privileges. Treat `.claude/docker-config.toml` and socket access as root-equivalent trust boundaries.
- **Never use `--privileged`:** `--privileged` grants every Linux capability, disables seccomp/AppArmor confinement, and exposes host devices. `scripts/container_run.py` intentionally does **not** expose a `--privileged` flag.
- **Rootless alternatives:** Prefer rootless Docker or `runtime = "podman"` when running on workstations where a root daemon is unnecessary.

---

## 4. Capability Reference (When Elevation Is Legitimate)

Most static firmware analysis (`binwalk`, `unsquashfs`, `dtc`, `strings`, Python scripts) requires **zero** Linux capabilities. Only grant a specific capability via `--cap-add` when strictly necessary:

| Scenario | Avoid | Minimal Alternative | Mitigation |
|----------|-------|---------------------|------------|
| Mounting ext4/squashfs loop images | `--privileged` | Prefer userspace tools (`unsquashfs`, `debugfs`, `e2tools`) first; if kernel mount is required, use `--cap-add=SYS_ADMIN` only inside a dedicated VM | Mount image `:ro`, keep `--network=none` |
| Capturing packet traces in a test container | `--privileged` | `--cap-add=NET_RAW --cap-add=NET_ADMIN` | Restrict to an isolated user-defined bridge network |
| Changing file ownership during package build | Running as root | Run container as non-root (`USER builder` / `--user 1000:1000`) | Match host UID/GID on output mount |

---

## 5. Volume Mount & Network Isolation Patterns

### Volume Mount Safety

- **Always mount input firmware and repository code read-only** (`--ro-mount` → `:ro`) so buggy extractors or untrusted artifacts cannot modify host source files.
- **Restrict read-write mounts** (`--rw-mount` → `:rw`) to a dedicated scratch or `output/` subdirectory.
- **Never mount host system directories** or the Docker socket inside analysis containers.
- **Named volumes vs bind mounts:** Use bind mounts (`--ro-mount` / `--rw-mount`) for explicit input/output handoff with the host, and ephemeral `--tmpfs` or named volumes for build caches so temporary files do not pollute the git working tree.

### Network Isolation Patterns

- **Offline analysis (default):** `--network=none` ensures extracted binaries or scripts cannot exfiltrate data or phone home.
- **Build/package download phase only:** Use `--network=bridge` only while building images (`docker build`) or fetching public SDK sources, then switch back to `--network=none` for analysis and execution.

---

## 6. Example Workflows

### Example 1: Isolated Firmware Extraction (`Dockerfile.analysis`)

```bash
# Build non-root analysis image
nix develop .#docker --command docker build \
  -f containers/Dockerfile.analysis -t glinet-firmware-analysis:latest .

# Preview hardened command (dry-run)
uv run python3 scripts/container_run.py --dry-run \
  --image glinet-firmware-analysis:latest \
  --ro-mount "$PWD/downloads:/home/analysis/firmware" \
  --rw-mount "$PWD/output:/home/analysis/output" \
  -- binwalk -e -C /home/analysis/output /home/analysis/firmware/glkvm-RM1-1.7.2-1128-1764344791.img
```

### Example 2: Multi-Distro Script Testing

```bash
uv run python3 scripts/container_run.py \
  --image python:3.12-slim \
  --ro-mount "$PWD:/workspace" \
  -- python3 /workspace/scripts/verify_traceability.py --docs-dir /workspace/docs --results-dir /workspace/results
```

### Example 3: Sandboxed Inspection of Untrusted Extracted Files

```bash
uv run python3 scripts/container_run.py \
  --image glinet-firmware-analysis:latest \
  --network none \
  --ro-mount "$PWD/output:/home/analysis/firmware" \
  -- file /home/analysis/firmware/sample.bin
```

### Example 4: Vendor SDK Build Environment (`Dockerfile.sdk-build`)

```bash
nix develop .#docker --command docker build \
  -f containers/Dockerfile.sdk-build -t glinet-rv1126-sdk:latest .

uv run python3 scripts/container_run.py \
  --image glinet-rv1126-sdk:latest \
  --ro-mount "$PWD/diy:/home/builder/diy" \
  --rw-mount "$HOME/.cache/glinet-comet-re/sdk:/home/builder/sdk" \
  -- bash -c "cd /home/builder/sdk && ls -la"
```
