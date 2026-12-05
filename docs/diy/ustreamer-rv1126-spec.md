# Clean-Room Specification: `uStreamer` v6.37 RV1126 Hardware Encoder Backend

**Status:** Complete binary/DWARF interface and RKMEDIA pipeline specification derived from shipped `/usr/bin/ustreamer`.
**Upstream Base:** `pikvm/ustreamer` v6.37 (GPL-3.0). <!-- cite: results/ustreamer_rv1126.toml#ustreamer_version -->
**Evidence Source:** Automated ELF32 `.symtab`/`.dynsym`/DWARF analysis (`scripts/analyze_ustreamer.py` → `results/ustreamer_rv1126.toml`). <!-- cite: results/ustreamer_rv1126.toml#has_dwarf_debug_info -->

---

## 1. Purpose & End-to-End Video Architecture

The shipped `/usr/bin/ustreamer` binary (`1,226,544` bytes, unstripped with full DWARF `.debug_*` sections) is a GL.iNet-modified fork of PiKVM's GPL-3.0 `uStreamer` v6.37 that is **absent from `gl-inet/buildroot-2018` and all public GL.iNet repositories**. <!-- cite: results/ustreamer_rv1126.toml#binary_size --> <!-- cite: results/ustreamer_rv1126.toml#has_dwarf_debug_info --> <!-- cite: results/buildroot_upstream.toml#ustreamer_present_in_upstream_buildroot -->

Analysis of `/usr/bin/ustreamer` reveals how all three unpublished GL.iNet components connect into a single pipeline: <!-- cite: results/ustreamer_rv1126.toml#kernel_integration_paths -->

```
HDMI Input
  └─► LT6911C bridge (I2C 1-002b, lt6911c.c)
        ├─► /sys/bus/i2c/devices/<hdmipatch>/resolution  ◄── /proc/gl-hw-info/hdmipatch (gl_hw_info.c)
        │     └─► ustreamer: us_stream_resolution_listener()
        └─► MIPI-CSI (rkcif_mipi_lvds) ─► /dev/video0
              └─► RKMEDIA VI ─► RK_MPI_SYS_Bind ─► RKMEDIA VENC (H264 / H265 / MJPEG)
                    └─► ustreamer (src/ustreamer/rv1126/rv1126.c)
                          ├─► HTTP MJPEG stream
                          └─► Shared memory sink (--rv1126-sink) ─► Janus (libjanus_ustreamer.so)
```

---

## 2. Modified Source Files & Custom Encoder Types

GL.iNet's modifications are concentrated in one new backend file (`ustreamer/rv1126/rv1126.c` + `rv1126.h`, `15,081` bytes across 11 symbols including stream integration) plus wiring in `encoder.c`, `options.c`, and `stream.c`: <!-- cite: results/ustreamer_rv1126.toml#rv1126_function_count --> <!-- cite: results/ustreamer_rv1126.toml#rv1126_total_code_bytes --> <!-- cite: results/ustreamer_rv1126.toml#embedded_source_files -->

- **Added encoder types (`--encoder`):** `RV1126-MJPEG`, `RV1126-H264`, `RV1126-H265` (`US_ENCODER_TYPE_RV1126_{MJPEG,H264,H265}`). <!-- cite: results/ustreamer_rv1126.toml#rv1126_encoder_types -->
- **Added CLI options (`options.c`):** <!-- cite: results/ustreamer_rv1126.toml#rv1126_cli_options -->
  - `--rv1126-sink <name>` — shared memory sink name for encoded RV1126 frames
  - `--rv1126-sink-mode <mode>` — sink permissions (default `660`)
  - `--rv1126-sink-rm` — unlink sink on exit
  - `--rv1126-sink-client-ttl <sec>` — sink client TTL
  - `--rv1126-sink-timeout <sec>` — sink lock timeout
  - `--rv1126-capture-device </dev/path>` — capture device path (default `/dev/video0`) <!-- cite: results/ustreamer_rv1126.toml#rv1126_cli_options -->

---

## 3. Recovered Data Types (`src/ustreamer/rv1126/rv1126.h`)

All 6 custom C types recovered from DWARF `.debug_info` (`results/ustreamer_rv1126.toml#rv1126_dwarf_types`): <!-- cite: results/ustreamer_rv1126.toml#rv1126_dwarf_types -->

```c
typedef enum RV1126_ENCODER_FORMAT {
    RV1126_ENCODER_FORMAT_H264  = 0,
    RV1126_ENCODER_FORMAT_H265  = 1,
    RV1126_ENCODER_FORMAT_MJPEG = 2,
    RV1126_ENCODER_FORMAT_JPEG  = 3,
    RV1126_ENCODER_FORMAT_MAX   = 4,
} RV1126_ENCODER_FORMAT;

typedef enum rv1126_venc_mode_e {
    RV1126_VENC_MODE_NORMAL,
    RV1126_VENC_MODE_SMART,
} RV1126_VENC_MODE;

typedef struct {
    u8 *data;
    uz  allocated;
} us_rv1126_buffer_s;

typedef struct {
    int                 fd;
    uint                fps_limit;
    us_rv1126_buffer_s *input_bufs;
    uint                n_input_bufs;
    us_rv1126_buffer_s *output_bufs;
    uint                n_output_bufs;
    /* active capture/encoder width, height, format, RKMEDIA channel IDs */
} us_rv1126_encoder_runtime_s;

typedef struct {
    /* device/name pointers */
    RV1126_ENCODER_FORMAT        format;
    uint                         bitrate;
    uint                         gop;
    uint                         quality;
    bool                         allow_dma;
    us_rv1126_encoder_runtime_s *run;
} us_rv1126_encoder_s;
```

Init parameters passed to `us_rv1126_encoder_init` (`us_rv1126_init_params_s`):
`vi_width`, `vi_height`, `src_fps`, `dst_fps`, `bitrate_kbps`, `gop`, `vi_format`, `vi_buffer_num`, `output_format`.

---

## 4. Backend Functions & RKMEDIA API Contract

### 4.1 RV1126 Functions (`results/ustreamer_rv1126.toml#rv1126_functions`) <!-- cite: results/ustreamer_rv1126.toml#rv1126_functions -->

| Function | Size | Role |
|---|---:|---|
| `us_rv1126_encoder_isp_preinit` | 208 B | One-time RKMEDIA/ISP pre-initialization (`RK_MPI_SYS_Init`) |
| `us_rv1126_encoder_init` | 5,528 B | Configures `VI` channel (`RK_MPI_VI_SetChnAttr`, `RK_MPI_VI_EnableChn`), creates `VENC` channel (`RK_MPI_VENC_CreateChn`, CBR/VBR/AVBR/SmartP RC params via `RK_MPI_VENC_SetRcParam` / `RK_MPI_VENC_SetRcQuality`), binds `VI` → `VENC` (`RK_MPI_SYS_Bind`) |
| `us_rv1126_encoder_deinit` | 2,468 B | Unbinds `VI` and `VENC` (`RK_MPI_SYS_UnBind`), destroys `VENC` (`RK_MPI_VENC_DestroyChn`), disables `VI` (`RK_MPI_VI_DisableChn`) |
| `us_rv1126_encoder_is_inited` | 16 B | Returns whether the RKMEDIA pipeline is currently active |
| `us_rv1126_get_frame` | 1,764 B | Pulls encoded media buffer (`RK_MPI_SYS_GetMediaBuffer`), reads pointer/size/timestamp/keyframe flag (`RK_MPI_MB_Get{Ptr,Size,Timestamp,Flag}`), copies into `us_frame_s`, and calls `RK_MPI_MB_ReleaseBuffer` |
| `us_rv1126_get_meta` | 36 B | Returns current encoder metadata |
| `us_rv1126_set_bitrate` / `set_encoder_bitrate` | 504 B / 1,216 B | Updates runtime bitrate via `RK_MPI_VENC_GetRcParam` + `RK_MPI_VENC_SetBitrate` / `RK_MPI_VENC_SetRcParam` |
| `us_rv1126_requeset_key_frame` | 896 B | Forces immediate IDR keyframe via `RK_MPI_VENC_RequestIDR` |
| `us_stream_resolution_listener` | 2,444 B | Background pthread reading `/proc/gl-hw-info/hdmipatch`, polling `/sys/bus/i2c/devices/<hdmipatch>/resolution`; calls `us_rv1126_encoder_deinit()` on `"no signal"` and re-initializes `VI` + `VENC` on `"%dx%d@%d"` changes (falling back to 1080p if unreadable) | <!-- cite: results/ustreamer_rv1126.toml#kernel_integration_paths -->

### 4.2 Complete RKMEDIA Import Surface (19 Functions)
All 19 `RK_MPI_*` symbols imported from `libeasymedia.so.1` (`results/ustreamer_rv1126.toml#rk_mpi_imports`): <!-- cite: results/ustreamer_rv1126.toml#rk_mpi_import_count --> <!-- cite: results/ustreamer_rv1126.toml#rk_mpi_imports -->
- **System:** `RK_MPI_SYS_Init`, `RK_MPI_SYS_Bind`, `RK_MPI_SYS_UnBind`, `RK_MPI_SYS_GetMediaBuffer`
- **Video Input (VI):** `RK_MPI_VI_SetChnAttr`, `RK_MPI_VI_EnableChn`, `RK_MPI_VI_DisableChn`
- **Video Encoder (VENC):** `RK_MPI_VENC_CreateChn`, `RK_MPI_VENC_DestroyChn`, `RK_MPI_VENC_GetRcParam`, `RK_MPI_VENC_SetRcParam`, `RK_MPI_VENC_SetBitrate`, `RK_MPI_VENC_SetRcQuality`, `RK_MPI_VENC_RequestIDR`
- **Media Buffer (MB):** `RK_MPI_MB_GetPtr`, `RK_MPI_MB_GetSize`, `RK_MPI_MB_GetFlag`, `RK_MPI_MB_GetTimestamp`, `RK_MPI_MB_ReleaseBuffer`

---

## 5. Clean-Room Implementation Path

Because `pikvm/ustreamer` v6.37 is open-source (GPL-3.0) and Rockchip's `rkmedia` headers (`rkmedia_api.h`, `rkmedia_vi.h`, `rkmedia_venc.h`, `rkmedia_buffer.h`) are standard Rockchip RV1126 SDK headers, reconstructing a clean-room `rv1126.c` patch requires only implementing the 8 `us_rv1126_*` functions over those 19 `RK_MPI_*` calls plus the `us_stream_resolution_listener` sysfs poller and `--rv1126-*` CLI flags. Note that full runtime validation requires either `libeasymedia.so.1` (from Rockchip's RV1126 SDK) or a pure V4L2/MPP replacement using Rockchip's open-source `mpp` (`librockchip_mpp`).
