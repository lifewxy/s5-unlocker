# S5 Unlocker Plugin SDK

Build and run custom `.S5P` plugins on the **Panasonic Lumix DC-S5 and DC-S5D (Firmware 2.9)** under **S5 Unlocker Always On Mode** — strictly in volatile RAM, with zero flash writes and no raw firmware addresses in your plugin code. *(Plugins do not run in Temporary Mode.)*

## How It Works

1. On boot, **Always On** loads `S5U.BIN` (the Stage-1 loader) from the root of your SD card (`Slot 2` first, then `Slot 1`), which chainloads `S5PLUG/S5UCORE.BIN` with no camera reflash.
2. `S5UCORE.BIN` loads up to **8 `.S5P` plugins** into a shared **64 KiB volatile RAM arena** (`0x07EEE000..0x07EFDFFF`), verifying each file's magic, ABI version, CRC-32, capability conflicts, and relocations.
3. By default (`LIST.TXT` absent), `S5UCORE.BIN` scans `S5PLUG/` for `.S5P` files and loads them alphabetically. Adding an explicit `S5PLUG/LIST.TXT` (one filename per line, `#` or `;` comments allowed, or an empty 0-byte `LIST.TXT` to disable plugins) always takes precedence.
4. Your plugin's `s5p_plugin_init(api, hooks)` registers callbacks and uses only the versioned host API tables (`sdk/s5p_abi.h`, `sdk/v35_services.h`, `sdk/colour_port.h`). Removing `S5U.BIN` or `S5PLUG/` from the SD card and rebooting always restores stock camera behaviour.

## Quick Start

Build any standalone `.S5P` plugin using `sdk/pack_s5p.py`:

```sh
# Standard ABI v1 plugin
python3 -B sdk/pack_s5p.py source/v3/plugins/synchro.c --name synchro --flags 0x11 --out .build/SYNCHRO.S5P

# Service-enabled plugin (dynamic arena_alloc + COLOUR_TABLE)
python3 -B sdk/pack_s5p.py labs/sdk/looks.c --name looks --flags 0x4000 --out .build/LOOKS.S5P
```

To rebuild `S5U.BIN`, `S5UCORE.BIN`, and the five stock plugins into `source/.build/v3/v11/`, run:

```sh
python3 -B source/build.py
```

### Toolchains

Both scripts accept `--toolchain auto|macos|gcc|llvm`:

- **macOS (`macos`, reference build):** Xcode Command Line Tools (`xcrun clang` + `xcrun ld`). Selected automatically on macOS.
- **Linux / Windows (`gcc`, alternative ELF build):** `arm-none-eabi-gcc` + `arm-none-eabi-ld` (links with a small freestanding `memcpy`/`memset`/`memmove` shim).
- **Linux / Windows (`llvm`, alternative ELF build):** `clang --target=armv7r-none-eabi` + `ld.lld`.

## Core Plugin Interface (`sdk/s5p_abi.h`)

### Lifecycle & Overlay Hooks (`s5p_hooks_t`)
- `on_standby_tick(info)` — Called at ~50 Hz while idle in standby.
- `on_rec_start(info)` — Called once when recording starts.
- `on_rec_frame(frame_idx)` — Called at ~50 Hz during recording.
- `on_rec_stop(info)` — Called once when recording stops (safe for flushing sidecars to SD).
- `on_osd_paint(osd, info)` — 512×384 8-bit CLUT overlay callback synced before display-0 flip with dirty-hook fallback (`0` = transparent, `1` = dark, `2` = white).

### Host Services (`s5p_host_api_t`)
- **Config files:** `cfg_read_int("MYPLUG.TXT", "key", &val)` — Reads integer `key=value` settings from `S5PLUG/`.
- **Sidecar writer:** `sidecar_open`, `sidecar_write_async`, `sidecar_close` — Buffers telemetry in DRAM during recording and writes a sidecar file beside the clip on stop.
- **500 Hz IMU stream:** `get_imu_sample(gyro, accel, &ts_us)` — Passive shadow reader with zero interference with IBIS/OIS.
- **View Assist & LUTs:** `get_view_assist`, `set_view_assist`, `hw_lut_load` — Read/toggle View Assist hooks and load `.VLT` LUTs into display RAM.
- **Clip & camera state:** `get_clip_info`, `get_exposure_info`, `get_lens_info` — Active `photo_style`, recording `qid`, `fps_num`/`fps_den`, ISO/Tv/Av, mode/gain dials, focal length, aperture, and focus position.
- **Live Synchro Scan & Dual ISO:** `set_shutter_synchro(target_dhz)` (0.1 Hz fine shutter trim) and `get_dual_iso` / `set_dual_iso` (`0=AUTO`, `1=LOW`, `2=HIGH`).
- **System health & audio:** `get_system_health` (sensor/body temp, battery mV, 1 ms ticks) and `get_audio_levels` (L/R dBFS).

## Runtime Services (`sdk/v35_services.h`, `sdk/colour_port.h`)

Plugins that need dynamic memory allocation, SD subfolder assets, or the `ISP_BACK` 3D LUT port set `S5P_CAP_V35_EXT` (`--flags 0x4000`, combinable with standard v1 flags except exclusive colour banks `S5P_CAP_BAYER16` and `S5P_CAP_ARIA2`):

1. **Backward-compatible query:** During `s5p_plugin_init(api, hooks)`, `S5UCORE.BIN` raises `api->api_minor` to `0x80` (`S5P_API_MINOR_V35`) and appends the service query table to `hooks`. Calling `s5p_v35_query()` on older `3.1` / `3.1.1` cores (`api_minor == 7`) safely returns `NULL`.
2. **Core service (`S5U_SVC_CORE`, v1):**
   - `arena_alloc(bytes, align)` — Init-only dynamic allocation from the 64 KiB arena so plugins allocate RAM only for assets present on the card.
   - `assets.name(folder, index, dst, cap)`, `assets.read(folder, index, exact_size)`, `assets.crc32(data, size)` — Init-only reads from `S5PLUG/<folder>/*` on the active SD slot.
3. **Colour-table port (`COLOUR_TABLE`, v1):**
   - `register_handler(fn)` — Exclusive owner for the `ISP_BACK` 3D LUT stage (photo + video). Camera LUT hooks install only when claimed and yield automatically whenever AREA 14 owns the selected Photo Style.
4. **Automatic rollback:** If `s5p_plugin_init()` returns non-zero, `S5UCORE.BIN` reclaims both static payload and dynamic `arena_alloc` memory and releases any claimed service port.

## Platform Limits & Safety Rules

- **Volatile RAM only:** Plugins cannot write to camera flash or NVRAM.
- **Freestanding C:** No `libc`, `malloc`, floating-point runtime, or library division helpers (`__aeabi_uidiv`); keep stack usage small.
- **Shared arena & file caps:** 64 KiB shared arena (`0x07EEE000..0x07EFDFFF`), up to 8 loaded plugins, and a **20,992-byte** per-plugin cap in `LIST.TXT` mode.
- **Exclusive hardware capabilities:** Capabilities such as `S5P_CAP_VIEW_ASSIST`, `S5P_CAP_SHUTTER_TG`, `S5P_CAP_DUAL_ISO`, `S5P_CAP_HW_LUT`, and `COLOUR_TABLE` can have only one owner; conflicting plugins are cleanly skipped.
- **Unwired stubs:** `hw_wfm_set()` is a no-op and `focus_step()` returns `-1` in `S5UCORE.BIN`.

## Reference Example & Tests

*(In a full repository checkout — `labs/` and `verify.py` are omitted from the standalone camera-source ZIP.)*

- **Reference plugin:** `labs/sdk/looks.c` (0 B static LUT BSS, dynamic 1-slot or 9-slot LUT loader, passive OSD badge).
- **Portable C11 tests:** `python3 -B labs/check.py`.
- **Offline ARMv7-R replay:** `python3 -B verify.py --arm` (macOS + Unicorn 2.1.4).

## Appendix: AREA 14 Private Colour-Bank Protocol

`S5P_CAP_BAYER16` and `S5P_CAP_ARIA2` negotiate private colour-bank ownership (`sdk/colour.h`); `S5UCORE.BIN` nulls `api->set_cinelook` except during init for `S5P_CAP_ARIA2`, and `AREA14` retains the `BAYER` save prefix. Live preview uses the 544-byte `B16L` page (`0x0109`, `source/v3/core/live.h`; result `6` is uncertain — read back before retrying; `SVA`/`SVB` rotate `BSV2` generations with unknown recipe bytes preserved, `look_save.h` / `save_live.h`).
