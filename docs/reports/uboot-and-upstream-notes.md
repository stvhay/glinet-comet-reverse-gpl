# U-Boot Binary & Upstream Investigation Notes

Consolidated from local session memory notes (`MEMORY.md`, removed 2026-12-22). Cross-references:
- [docs/GPL-COMPLIANCE-ANALYSIS.md](../GPL-COMPLIANCE-ANALYSIS.md)
- [docs/analysis/uboot-version.md](../analysis/uboot-version.md)
- [docs/analysis/sdk-assembly.md](../analysis/sdk-assembly.md)

## Upstream Contacts

- **samueldr** — Knowledgeable about Rockchip BSPs and kernel module licensing. Opened `gl-inet/kernel-4.19#1`. Values precise, narrowly-scoped issues. Corrected us on `bcmdhd` (in-tree, not out-of-tree). Good ally for verifying completeness of any future source release.
- **duzefu** — GL.iNet employee who published the repos and closed `glkvm#86`. Stated he is "not responsible for the maintenance of other repo" regarding U-Boot. Responds to issues.

## Verified BSP Commit Hashes

| GL.iNet Repo | BSP Origin | BSP Commit | Verification |
| --- | --- | --- | --- |
| `buildroot-2018` (`4a4f065a`) | `buildroot/buildroot` `rockchip/2018.02-rc3` | `a439fb32a06a78a2283aa03e32cabb6e531e73bd` | 15,835 shared blobs all SHA-identical. GL.iNet repo is a strict subset: missing `board/rockchip/` (308 files) and `package/rockchip/` (1,027 files). Zero GL.iNet additions. |
| `kernel-4.19` (`fc316e95`) | Rockchip BSP kernel (via GitHub cross-fork) | `cc9228323509bf2bd59ed73ade9dd3276c97549c` | `drivers/`, `include/`, `net/` subtree SHAs identical. `arch/` differs only due to 2 dropped `arch/sh/` files. Total 14 trivial files dropped. Zero GL.iNet additions. |

Both repos: "first commit" by `xiaojiang2017` (2026-01-23), squashed history, no GL.iNet modifications.

## Investigation Lessons

### Fact-check before filing issues
Always verify claims against actual repo contents at the source level. The `.defconfig` in `buildroot-2018` root looked like evidence of an untouched repo but was just a standard Buildroot artifact — drop weak evidence and keep strong evidence.

### `bcmdhd` is in-tree
The `bcmdhd` WiFi driver is included in the Rockchip BSP under `drivers/net/wireless/rockchip_wlan/rkwifi/bcmdhd/` and builds as a module via `obj-m`. It is not out-of-tree.

## U-Boot Analysis Findings (Observed from Firmware)

- **Version:** `U-Boot 2017.09-gfd8bfa2acd-dirty #vscode` (built Nov 27 2025, 08:06:12 UTC)
- **Commit `fd8bfa2acd`:** Does not exist in `rockchip-linux/u-boot` or `u-boot/u-boot` — originates from a private GL.iNet fork.
- **HTTPD recovery server:** Embedded web server with full HTML pages for firmware update, U-Boot update, and ART update. Strings include `HTTP server is starting at IP`, `start web server for firmware recovery`, and `httpd`.
- **Derived from `pepe2k/u-boot_mod` (GPL-2.0):** HTML pages link to `https://github.com/pepe2k/u-boot_mod` (MIPS/Atheros U-Boot 1.1.4), indicating GL.iNet ported its HTTPD/HTML code into Rockchip U-Boot 2017.09.
- **Recovery modes:** key, USB, env, misc, cmd, rockusb, bootrom.
- **Version tag in HTML:** `uboot2.0 version:25.11.27`.
- **Branding:** No GL.iNet branding in binary strings (no `gl-inet`, `glinet`, `comet`, `rm1`).
- **Binary size:** 841 KB decompressed, 11,305 strings.
- **Board:** `evb_rv1126` (Rockchip RV1126), `arch=arm`, `cpu=armv7`.
- **GPL significance:** U-Boot (GPL-2.0+) + `pepe2k/u-boot_mod` (GPL-2.0) derivative work with no published source and a private commit hash.

## GitHub API Tips for Repo Investigation

- `gh api 'repos/OWNER/REPO/git/trees/HEAD?recursive=1'` returns the full file tree; check `.truncated`.
- The Contents API (`repos/OWNER/REPO/contents/PATH`) can fail silently on large directories; prefer the Trees API.
- For large files, fall back to `curl -sL "https://raw.githubusercontent.com/OWNER/REPO/BRANCH/PATH"`.
- `gh api repos/OWNER/REPO/git/blobs/SHA` sometimes returns empty; raw URLs are more reliable.
