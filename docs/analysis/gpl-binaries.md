# GPL-Licensed Binaries

[← Analysis Reports](SUMMARY.md)

---

The firmware contains BusyBox, GNU Coreutils, and several other GPL-licensed tools that require source code disclosure.

## BusyBox

| Property | Value |
|----------|-------|
| Version | 1.27.2 | <!-- cite: results/rootfs.toml#busybox_version -->
| Build Date | 2025-11-27 08:14:38 UTC |
| Location | /bin/busybox |
| Size | 895,608 bytes |
| License | GPL-2.0 |

BusyBox provides most shell utilities as a single binary with symlinks.

## GNU Coreutils

| Property | Value |
|----------|-------|
| Location | /usr/bin/coreutils | <!-- cite: results/rootfs.toml#gpl_binaries -->
| Size | 1,050,516 bytes |
| License | GPL-3.0+ |

## Other GPL Tools

| Tool | License | Found | Notes |
|------|---------|-------|-------|
| `bash` | GPL-3.0+ | Yes | Standalone shell <!-- cite: results/rootfs.toml#gpl_binaries --> |
| `gzip`, `tar`, `grep`, `sed`, `awk` | GPL-2.0 | Yes | BusyBox applets <!-- cite: results/rootfs.toml#gpl_binaries --> |
| `vim` | Vim (GPL-compatible) | Yes | Text editor <!-- cite: results/rootfs.toml#gpl_binaries --> |
| `ustreamer` (6.37) | GPL-3.0+ | Yes | Modified with RV1126 hardware encoder <!-- cite: results/buildroot_upstream.toml#ustreamer_shipped_version --> |
| `janus` (1.3.1) | GPL-3.0 | Yes | WebRTC gateway <!-- cite: results/buildroot_upstream.toml#copyleft_packages --> |

## GPL Compliance

For each GPL-licensed binary, GL.iNet must provide:

- Source code (or reference to exact upstream version)
- Build configuration
- Any patches applied
- Build instructions

## See Also

- [Automated License Detection](licenses.md)
- [GPL Compliance Analysis](../GPL-COMPLIANCE-ANALYSIS.md)
