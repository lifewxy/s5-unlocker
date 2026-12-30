# S5 Unlocker Camera Plugin SDK

S5 Unlocker plugins are independently versioned `.S5P` binaries running on top of `S5UCORE.BIN` (separate from the S5 Unlocker installer release). `S5UCORE.BIN` provides the `S5P_ABI_VER = 1` interface (`sdk/s5p_abi.h`) plus versioned runtime services (`sdk/v35_services.h`, `sdk/colour_port.h`), dynamic init-time arena allocation, and drop-in `.S5P` discovery.

## Build the core and plugins

Build Stage-1 `S5U.BIN`, `S5UCORE.BIN`, and the five stock plugins into `source/.build/v3/v11/`:

```sh
python3 -B source/build.py
```

Build any standalone `.S5P` plugin:

```sh
# Standard ABI v1 plugin
python3 -B sdk/pack_s5p.py source/v3/plugins/synchro.c --name synchro --flags 0x11 --out .build/SYNCHRO.S5P

# Service-enabled plugin (e.g. dynamic arena_alloc + COLOUR_TABLE)
python3 -B sdk/pack_s5p.py labs/sdk/looks.c --name looks --flags 0x4000 --out .build/LOOKS.S5P
```

### Toolchains

`sdk/pack_s5p.py` and `source/build.py` support three ARMv7-R Thumb-2 toolchains (`--toolchain auto|macos|gcc|llvm`):

- **macOS (`macos`, reference build)**: Xcode Command Line Tools (`xcrun clang` + `xcrun ld`). Selected automatically on macOS.
- **Linux / Windows (`gcc`, alternative ELF build)**: `arm-none-eabi-gcc` + `arm-none-eabi-ld` (GNU Arm Embedded Toolchain, links with a tiny freestanding `memcpy`/`memset`/`memmove` shim for aggregate copies).
- **Linux / Windows (`llvm`, alternative ELF build)**: `clang --target=armv7r-none-eabi` + `ld.lld`.

CI builds the GCC and LLVM targets on Linux on every push and pull request. The macOS build and ARM replay job is available manually via `workflow_dispatch`. Native Windows builds and camera operation with ELF-built binaries remain unverified.

## ABI v1 + versioned runtime services

Standard plugins use `sdk/s5p_abi.h` (extensions through `api_minor = 7`, or `11` during `AREA14` init). Service plugins include `sdk/v35_services.h` (and `sdk/colour_port.h` if claiming the colour-table port) and pack with `--flags 0x4000` (`S5P_CAP_V35_EXT`, combinable with standard v1 capability flags except exclusive colour-bank modes `S5P_CAP_BAYER16` and `S5P_CAP_ARIA2` which disallow additional capability flags):

1. **Safe legacy-core rejection:** `s5p_host_api_t` layout and lifetime are unchanged. During `s5p_plugin_init(api, hooks)`, `S5UCORE.BIN` sets `api->api_minor = 0x80` (`S5P_API_MINOR_V35`) and passes an extended `s5p_v35_init_t` guarded by magic `"S535"` and version `1` in `hooks`. On older `3.1`/`3.1.1` cores (`api_minor = 7`), `s5p_v35_query()` returns `NULL` immediately without reading past `s5p_hooks_t` or `s5p_host_api_t`.
2. **Core service (`S5U_SVC_CORE`, v1):**
   - `arena_alloc(bytes, align)` — init-only dynamic allocation from the 64 KiB plugin arena (aligned to actual arena addresses). Plugins allocate only the RAM needed for assets present on the card.
   - `assets.name(folder, index, dst, cap)`, `assets.read(folder, index, exact_size)`, `assets.crc32(data, size)` — init-only read access to `S5PLUG/<folder>/*` on the active SD slot.
3. **Colour-table port (`COLOUR_TABLE`, v1):**
   - `register_handler(fn)` — exclusive owner registration for the camera's 3D LUT stage (`ISP_BACK` photo + view/video builders on DC-S5 FW 2.9). The camera hooks install only when a plugin claims this port, and automatically defer to AREA 14 when an active AREA 14 grade owns the selected Photo Style.
4. **Full v1 hook access:** Service plugins can register standard `s5p_hooks_t` callbacks (`on_standby_tick`, `on_osd_paint`, recording hooks) alongside runtime services.
5. **Automatic rollback:** If `s5p_plugin_init()` returns non-zero, the host zeroes and reclaims both static payload and dynamic `arena_alloc` memory and releases any service port claimed during init.

## Drop-in `.S5P` discovery

When `S5PLUG\LIST.TXT` is absent on the card, `S5UCORE.BIN` scans `S5PLUG\*.S5P` (up to 8 valid plugins, sorted case-insensitively) and loads them automatically. Adding an explicit `LIST.TXT` — including an empty 0-byte `LIST.TXT` to disable plugins — always overrides auto-discovery.

## Runtime limits and notes

- **Plugin arena**: `S5UCORE.BIN` provides a **64 KiB** shared plugin arena (`0x07EEE000..0x07EFDFFF`) and up to 8 loaded plugins. The larger 116 KiB macros in `s5p_abi.h` are legacy Stage-1 constants.
- **Per-plugin file size**: In `LIST.TXT` manifest mode, each `.S5P` file is capped at **20,992 bytes** (24 KiB scratch minus 3.5 KiB manifest headroom).
- **Unwired stubs**: `hw_wfm_set()` is a no-op and `focus_step()` returns `-1` in `S5UCORE.BIN`.
- **Colour bank**: `S5P_CAP_BAYER16` and `S5P_CAP_ARIA2` negotiate private colour-bank ownership with `S5UCORE.BIN` (`sdk/colour.h`). `S5UCORE.BIN` sets `api->set_cinelook = NULL` except during init for a plugin holding `S5P_CAP_ARIA2`. The `AREA14` plugin retains the `BAYER` filename prefix for saved looks.

## Live preview and editable recall

The 544-byte `B16L` page uses protocol `0x0109`. See `source/v3/core/live.h` for operations and result codes. Reject unknown versions, inactive slots, and stale epochs. Preview and restore are temporary. Only save on explicit request. Result `6` means the outcome is uncertain — read back before any further action.

`SVA` and `SVB` rotate by generation. Preserve both on upgrade. See `look_save.h` and `save_live.h` for validation. `BSV2` saves hold a 512-byte compiled grade and 1024 bytes of editable data. Preserve unknown recipe contents. The newest valid save takes precedence over the matching `BIN`.

## Reference example & tests

In a full repository checkout (these `labs/` and verification files are not bundled in the standalone camera-source ZIP):

- Reference plugin: [labs/sdk/looks.c](../labs/sdk/looks.c) (dynamic 1-slot or 9-slot LUT loader + passive OSD indicator, 0 B static LUT BSS).
- Portable C11 host test: `python3 -B labs/check.py` (tests legacy `api_minor` 0..15 rejection, dynamic allocation, duplicate handling, S5 eligibility hooks, AREA 14 veto, and OSD paint).
- Offline ARMv7-R replay: `python3 -B verify.py --arm` (macOS + Unicorn 2.1.4).
