
# GPL Compliance Timeline & Firmware Monitoring

Automated compliance ledger and firmware release history for **GL.iNet Comet (GL-RM1)[^1]**, suitable for tracking vendor remediation over time.

## Compliance Summary

| Metric | Value |
|--------|-------|
| **Device** | GL.iNet Comet (GL-RM1)[^1] |
| **First Notification Date** | 2025-12-10[^1] |
| **Latest Ledger Date** | 2026-12-05[^1] |
| **Days Since First Notification** | 360[^1] |
| **Tracked Firmware Releases** | 11[^1] |
| **Latest Firmware Release** | `v1.10.3[^2]` (2026-11-24 08:40:15[^2]) | <!-- cite: results/firmware_releases.toml#latest_version -->
| **Open GPL/LGPL Violations** | 2[^1] |
| **Partial Compliance Items** | 3[^1] |
| **Resolved Items** | 3[^1] |

## Tracked GPL/LGPL Violations

| ID | Component | License | Status | First Detected | Latest Affected | First Notified | Resolved | Summary |
|----|-----------|---------|--------|----------------|-----------------|----------------|----------|---------|
| `GPL-001` | uStreamer 6.37 (custom RV1126 encoders) | GPL-3.0 | **open** | `v1.7.2` | `v1.10.3` | 2025-12-10 | - | Modified GPL-3.0 uStreamer with custom RV1126 H.264/H.265/MJPEG backend absent from all public GL.iNet repos. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-002` | U-Boot 2017.09 | GPL-2.0+ | **open** | `v1.7.2` | `v1.10.3` | 2025-12-10 | - | Modified U-Boot 2017.09 bootloader source completely unpublished and omitted from glkvm-opensdk-rv1126. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-003` | Linux Kernel 4.19.111 (lt6911c, gl_hw_info, RM1 DTS delta) | GPL-2.0 | **partial** | `v1.7.2` | `v1.10.3` | 2025-12-10 | - | Base kernel & RM1 DTS/defconfig published, but 2 compiled-in drivers (lt6911c, gl_hw_info) missing and 15 semantic DTB diffs remain. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-004` | Buildroot RM1 defconfig & upgraded copyleft recipes | GPL-2.0+ / GPL-3.0 | **partial** | `v1.7.2` | `v1.10.3` | 2025-12-10 | - | 42 audited copyleft packages: 16 enabled & matched, 21 not enabled in RM1 defconfig, 4 version mismatches (janus, htop, wg, i2c-tools). | <!-- cite: results/compliance_ledger.toml#violations -->
| `LGPL-001` | FFmpeg 4.1.3 & glibc 2.28 re-linking documentation | LGPL-3.0 / LGPL-2.1+ | **partial** | `v1.7.2` | `v1.10.3` | 2025-12-10 | - | FFmpeg recipe exists (LGPL-3.0) but disabled in RM1 defconfig; bundled toolchain glibc source offer and re-linking guidance missing. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-005` | BusyBox 1.27.2 | GPL-2.0 | **resolved** | `v1.7.2` | `v1.7.2` | 2025-12-10 | 2026-01-23 | Exact .config match (0 diffs) verified in gl-inet/buildroot-2018. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-006` | GNU Coreutils 8.30, BlueZ 5.50, and bcmdhd WiFi driver | GPL-2.0 / GPL-3.0+ | **resolved** | `v1.7.2` | `v1.7.2` | 2025-12-10 | 2026-01-23 | Published and enabled in gl-inet/buildroot-2018 and gl-inet/kernel-4.19. | <!-- cite: results/compliance_ledger.toml#violations -->
| `GPL-007` | KVMD Application (gl-inet/glkvm) | GPL-3.0 | **resolved** | `v1.7.2` | `v1.7.2` | 2025-12-10 | 2025-12-10 | Publicly available under GPL-3.0 at gl-inet/glkvm. | <!-- cite: results/compliance_ledger.toml#violations -->

## Compliance Timeline

| Date | Category | Firmware | Milestone | Evidence |
|------|----------|----------|-----------|----------|
| 2025-12-10 | `analysis` | `v1.7.2` | Initial black-box GPL compliance analysis of RM1 firmware v1.7.2 | results/binwalk.toml, results/rootfs.toml, results/uboot.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2025-12-10 | `notification` | `v1.7.2` | Community GPL source code request posted on GL.iNet forum | docs/GPL-COMPLIANCE-ANALYSIS.md | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-01-15 | `vendor_release` | `v1.7.2` | GL.iNet published initial squashed kernel-4.19 and buildroot-2018 repos | results/bsp_repos.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-01-23 | `vendor_release` | `v1.7.2` | GL.iNet updated kernel-4.19 (RM1 DTS/defconfig) and buildroot-2018 (RM1 defconfig/overlays) | results/bsp_repos.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-03-20 | `firmware_release` | `v1.8.2` | GL.iNet re-published legacy RM1 images with 64-byte trailer and shipped v1.8.0-v1.8.2 | results/firmware_releases.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-06-11 | `vendor_release` | `v1.9.2` | GL.iNet published glkvm-opensdk-rv1126 build wrapper and cross-toolchains | results/bsp_repos.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-11-24 | `firmware_release` | `v1.10.3` | GL.iNet released RM1 firmware v1.10.3 | results/firmware_releases.toml | <!-- cite: results/compliance_ledger.toml#events -->
| 2026-12-05 | `reconstruction` | `v1.7.2` | Completed kernel/Buildroot/uStreamer parity audits and clean-room DIY drivers | results/kernel_upstream.toml, results/buildroot_upstream.toml, results/kernel_drivers.toml, results/ustreamer_rv1126.toml | <!-- cite: results/compliance_ledger.toml#events -->

## Tracked Firmware Releases (11[^2] Total)

| Version | Stage | Release Date | Size (bytes) | SHA-256 Prefix | Open | Partial | Resolved | Deep Audit |
|---------|-------|--------------|-------------:|----------------|-----:|--------:|---------:|:----------:|
| `v1.10.3` | `RELEASE` | 2026-11-24 | 189,282,840 | `8c26a2baf83ff378` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.10.1` | `RELEASE` | 2026-09-17 | 189,032,984 | `dba2d0f9c45099a6` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.9.2` | `RELEASE` | 2026-06-09 | 157,633,048 | `9fe9ae5865737b3a` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.9.0` | `RELEASE` | 2026-04-29 | 157,555,224 | `761ecb0fbc4b49c7` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.8.2` | `RELEASE` | 2026-03-20 | 156,838,424 | `96bf7852bb7b7889` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.8.1` | `RELEASE` | 2026-03-20 | 155,466,264 | `d5c649d85256e06a` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.8.0` | `RELEASE` | 2026-03-20 | 229,104,152 | `17ac8bfbe002e4d7` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.7.2` | `RELEASE` | 2026-03-20 | 273,547,800 | `d232a20d7d22fd19` | 2 | 3 | 3 | Yes | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.5.0` | `RELEASE` | 2026-03-20 | 268,601,880 | `690e525f7dc3c6da` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.4.2` | `RELEASE` | 2026-03-20 | 254,927,384 | `b2e4dc8892bf5854` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->
| `v1.3.1` | `RELEASE` | 2026-03-20 | 232,290,840 | `02b1184884e82b95` | 2 | 3 | 3 | Pending | <!-- cite: results/firmware_releases.toml#releases -->

## Reproducing This Report

```bash
nix develop
uv run python3 scripts/monitor_releases.py --write
uv run python3 scripts/compliance_ledger.py --sync-releases --write
uv run python3 scripts/render_template.py templates/wiki/Compliance-Timeline.md.j2 wiki/Compliance-Timeline.md
```

---


## Sources

[^1]: [scripts/compliance_ledger.py](../scripts/compliance_ledger.py) - `uv run python3 scripts/compliance_ledger.py --sync-releases --write`
[^2]: [scripts/monitor_releases.py](../scripts/monitor_releases.py) - `GET https://firmware-api.gl-inet.com/cloud-api/kvm?model=rm1`