# Automated License Detection

[← Analysis Reports](SUMMARY.md)

---

Automated analysis of licenses in GL.iNet Comet firmware.

Generated: 2025-12-11T06:21:51Z

## License Detection Methods

1. **Binary string extraction** - Search for license text in executables
2. **Python package metadata** - Parse `*.dist-info/METADATA` files
3. **License file analysis** - Identify license type from COPYING/LICENSE files
4. **Known library lookup** - Cross-reference against known open source licenses

## Binary License Strings

License information extracted from executable binaries:

| Binary | License String | Detected License |
|--------|----------------|------------------|
| `busybox` | Licensed under GPLv2. See source distribution for detailed... | GPL-2.0 |
| `coreutils` | License GPLv3+: GNU GPL version 3 or later <https://gnu.org/... | GPL-3.0 |
| `gdb` |                     GNU GENERAL PUBLIC LICENSE... | Unknown |

## Python Package Licenses

Python package license texts are indexed in the **License File Analysis** table below (`*.dist-info/LICENSE*`).

## License File Analysis

License types identified from LICENSE/COPYING file contents:

| File | Detected License | Category |
|------|------------------|----------|
| `/usr/lib/python3.12/site-packages/shellingham-1.5.4.dist-info/LICENSE` | Unknown | Unknown |
| `/usr/lib/python3.12/site-packages/async_lru-2.0.4.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/scikit_build_core-0.10.7.dist-info/licenses/LICENSE` | Unknown | Unknown |
| `/usr/lib/python3.12/site-packages/pexpect-4.9.0.dist-info/LICENSE` | ISC | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/scikit_build_core/_vendor/pyproject_metadata/LICENSE` | MIT | Permissive |
| `/usr/lib/python3.12/site-packages/netifaces-0.11.0.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/python_periphery-2.4.1.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/zstandard-0.23.0.dist-info/LICENSE` | BSD | Permissive |
| `/usr/lib/python3.12/site-packages/jaraco.classes-3.4.0.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/pyusb-1.2.1.dist-info/LICENSE` | BSD | Permissive |
| `/usr/lib/python3.12/site-packages/multidict-6.1.0.dist-info/LICENSE` | Apache-2.0 | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/ptyprocess-0.7.0.dist-info/LICENSE` | ISC | Permissive |
| `/usr/lib/python3.12/site-packages/aiosignal-1.3.1.dist-info/LICENSE` | Apache-2.0 | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/rapidfuzz-3.10.0.dist-info/licenses/LICENSE` | MIT | Permissive |
| `/usr/lib/python3.12/site-packages/crashtest-0.4.1.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/pygments-2.17.2.dist-info/licenses/LICENSE` | BSD | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/spidev-3.6.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/psutil-5.9.7.dist-info/LICENSE` | BSD-3-Clause | Permissive |
| `/usr/lib/python3.12/site-packages/msgpack-1.1.0.dist-info/COPYING` | Apache-2.0 | Permissive | <!-- cite: results/rootfs.toml#shared_libraries -->
| `/usr/lib/python3.12/site-packages/kvmd-4.82.dist-info/LICENSE` | GPL-3.0 | Copyleft |
| `/usr/lib/python3.12/site-packages/pillow-10.3.0.dist-info/LICENSE` | Unknown | Unknown | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/requests-2.32.3.dist-info/LICENSE` | Unknown | Unknown |
| `/usr/lib/python3.12/site-packages/asyncinotify-4.2.1.dist-info/LICENSE` | MPL-2.0 | Weak Copyleft | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/tomlkit-0.13.2.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/python_dateutil-2.6.0.dist-info/LICENSE` | BSD | Permissive |
| `/usr/lib/python3.12/site-packages/aiohttp-3.10.5.dist-info/LICENSE.txt` | Apache-2.0 | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/six-1.16.0.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/aiohappyeyeballs-2.4.0.dist-info/LICENSE` | Unknown | Unknown | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/pycares-4.4.0.dist-info/LICENSE` | MIT | Permissive | <!-- cite: results/rootfs.toml#license_files -->
| `/usr/lib/python3.12/site-packages/pyserial_asyncio-0.6.dist-info/LICENSE.txt` | BSD-3-Clause | Permissive | <!-- cite: results/rootfs.toml#license_files -->

## Shared Library Licenses

Licenses for shared libraries (from known database):

| Library | License | Category | Source Disclosure |
|---------|---------|----------|-------------------|
| `libjson-c.so.3.0.1` | MIT | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libpcrecpp.so.0.0.1` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libevent_pthreads-2.1.so.7.0.1` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libnl-3.so.200.26.0` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libboost_chrono.so.1.66.0` | BSL-1.0 | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libgio-2.0.so.0.6400.4` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libspeexdsp.so.1.5.0` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libnl-nf-3.so.200.26.0` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libnl-genl-3.so.200.26.0` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libogg.so.0.8.3` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libgnutls-openssl.so.27.0.2` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libpython3.so` | PSF-2.0 | Unknown | No |
| `libevent_openssl-2.1.so.7.0.1` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libjansson.so.4.10.0` | MIT | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libavdevice.so.58.5.100` | LGPL-3.0 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
| `libboost_unit_test_framework.so.1.66.0` | BSL-1.0 | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libavcodec.so.58.35.100` | LGPL-3.0 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
| `libgobject-2.0.so.0.6400.4` | LGPL-2.1 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libdrm_rockchip.so.1.0.0` | MIT | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libncurses.so.6.0` | MIT | Permissive | No |
| `libavutil.so.56.22.100` | LGPL-3.0 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
| `librga.so.2.1.0` | Apache-2.0 | Permissive | No | <!-- cite: results/rootfs.toml#license_files -->
| `libbluetooth.so.3.18.16` | GPL-2.0 | Copyleft | Yes (full) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libswresample.so.3.3.100` | LGPL-3.0 | Copyleft | Yes (library only) | <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
| `libeasymedia.so.1.0.1` | Apache-2.0 | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libcrypto.so.1.1` | OpenSSL | Permissive | No |
| `libmad.so.0.2.1` | GPL-2.0 | Copyleft | Yes (full) | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libopus.so.0.8.0` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libpng16.so.16.37.0` | Zlib | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libboost_system.so.1.66.0` | BSL-1.0 | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libglib-2.0.so.0.6400.4` | LGPL-2.1 | Copyleft | Yes (library only) |
| `libstdc++.so.6.0.25-gdb.py` | GPL-3.0-with-GCC-exception | Unknown | No | <!-- cite: results/rootfs.toml#shared_libraries -->
| `libgcc_s.so.1` | GPL-3.0-with-GCC-exception | Unknown | No |
| `libpcreposix.so.0.0.5` | BSD-3-Clause | Permissive | No | <!-- cite: results/rootfs.toml#shared_libraries -->

## Summary

### Components Requiring Source Disclosure

The following components are under copyleft licenses and require source code disclosure:

- File: /usr/lib/python3.12/site-packages/asyncinotify-4.2.1.dist-info/LICENSE (MPL-2.0) <!-- cite: results/rootfs.toml#license_files -->
- File: /usr/lib/python3.12/site-packages/kvmd-4.82.dist-info/LICENSE (GPL-3.0) <!-- cite: results/rootfs.toml#license_files -->
- Library: libavcodec.so.58.35.100 (LGPL-3.0) <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
- Library: libavdevice.so.58.5.100 (LGPL-3.0) <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
- Library: libavutil.so.56.22.100 (LGPL-3.0) <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->
- Library: libbluetooth.so.3.18.16 (GPL-2.0) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libgio-2.0.so.0.6400.4 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libglib-2.0.so.0.6400.4 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libgnutls-openssl.so.27.0.2 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libgobject-2.0.so.0.6400.4 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libmad.so.0.2.1 (GPL-2.0) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libnl-3.so.200.26.0 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libnl-genl-3.so.200.26.0 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libnl-nf-3.so.200.26.0 (LGPL-2.1) <!-- cite: results/rootfs.toml#shared_libraries -->
- Library: libswresample.so.3.3.100 (LGPL-3.0) <!-- cite: results/rootfs.toml#shared_libraries, results/buildroot_upstream.toml#ffmpeg_version3_enabled -->

### License Category Counts

| Category | Count |
|----------|-------|
| Copyleft (GPL, LGPL, MPL) | 15 |
| Permissive (MIT, BSD, Apache) | 18 |

### Source Disclosure Requirements

| License | Disclosure Scope |
|---------|------------------|
| GPL-2.0, GPL-3.0 | Complete source for derivative work |
| LGPL-2.1, LGPL-3.0 | Library source + re-linking capability |
| MPL-2.0 | Modified files only |
| MIT, BSD, Apache-2.0 | None (permissive) |

---

*Note: This is automated detection and may not be comprehensive. Manual verification recommended for legal compliance.*
