# GL.iNet Comet (GL-RM1) GPL Compliance Analysis

Independent, reproducible black-box analysis of the GL.iNet Comet (GL-RM1) KVM firmware to track GPL/LGPL source-code compliance and document clean-room hardware/software interfaces.

## Current Compliance Status

GL.iNet published `gl-inet/kernel-4.19`, `gl-inet/buildroot-2018` (January 2026), and `gl-inet/glkvm-opensdk-rv1126` (June 2026), resolving BusyBox, Coreutils, BlueZ, and `bcmdhd` source availability <!-- cite: results/bsp_repos.toml#kernel_repo_url, results/bsp_repos.toml#buildroot_repo_url, results/bsp_repos.toml#sdk_repo_url -->. Significant GPL/LGPL compliance gaps remain open in shipped firmware — including the modified `uStreamer` RV1126 hardware encoder, `U-Boot` bootloader modifications, compiled-in `lt6911c` and `gl_hw_info` kernel drivers, and 15 semantic device-tree differences <!-- cite: results/kernel_upstream.toml#missing_driver_count, results/kernel_upstream.toml#semantic_property_diff_count, results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot -->.

## Quick Links

- **[GPL Compliance Analysis](GPL-COMPLIANCE-ANALYSIS)** — Legal and technical compliance breakdown
- **[Compliance Timeline & Release Monitoring](Compliance-Timeline)** — Automated ledger of firmware releases and remediation milestones
- **[Firmware Analysis Summary](SUMMARY)** — Index of all static analysis, protocol, and build-reproduction reports
- **[Usage Guide](Usage-Guide)** — How to run the Nix/Python analysis and verification suite
- **[Clean-Room DIY Reconstruction](https://github.com/stvhay/glinet-comet-reverse-gpl/tree/main/docs/diy)** — Driver specs, DTSI parity overlay, and kernel reconstruction

## About This Wiki

This wiki is synced from the [repository documentation](https://github.com/stvhay/glinet-comet-reverse-gpl/tree/main/docs) and rendered from structured `results/*.toml` caches. Use the sidebar to browse reports and technical references.

## Resources

- [GL.iNet Forum Discussion](https://forum.gl-inet.com/t/comet-gl-rm1-and-open-source/55955)
- [GL.iNet KVMD Source (`gl-inet/glkvm`)](https://github.com/gl-inet/glkvm)
- [GL.iNet Kernel (`gl-inet/kernel-4.19`)](https://github.com/gl-inet/kernel-4.19)
- [GL.iNet Buildroot (`gl-inet/buildroot-2018`)](https://github.com/gl-inet/buildroot-2018)
- [GL.iNet OpenSDK (`gl-inet/glkvm-opensdk-rv1126`)](https://github.com/gl-inet/glkvm-opensdk-rv1126)
- [GPL v2 License Text](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html)
