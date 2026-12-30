# Service SDK reference plugin & replay

Reference plugin ([looks.c](looks.c)) and offline verification suite for the [Camera Plugin SDK](../../sdk/SDK.md).

[Issue #74](https://github.com/rileydeacon/s5-unlocker/issues/74) by Roki inspired the LUT example and file format. This directory contains our independent C implementation and generated test tables.

## What lives where

- **Canonical SDK headers:** [sdk/v35_services.h](../../sdk/v35_services.h) and [sdk/colour_port.h](../../sdk/colour_port.h).
- **Camera runtime (built with `python3 -B source/build.py`):** [source/v3/core/v35_runtime.h](../../source/v3/core/v35_runtime.h), [source/v3/core/s5_camera_hooks.h](../../source/v3/core/s5_camera_hooks.h), [source/v3/core/stage2.s](../../source/v3/core/stage2.s), `s5u_entry.c`, and `s5p_host.c`.
- **Reference plugin & tests (here):** [looks.c](looks.c) (0 B static LUT BSS, dynamic `arena_alloc`, passive v1 OSD badge), [test_looks.c](test_looks.c), [build.py](build.py), [replay.py](replay.py), [comparison.py](comparison.py), and [discovery.py](discovery.py).

## Verification

- `python3 -B labs/check.py` (portable C11, runs on macOS, Linux, and Windows): tests [test_looks.c](test_looks.c) against [looks.c](looks.c) — legacy `api_minor` 0..15 rejection, dynamic allocation, duplicate style handling, S5 eligibility hooks, AREA 14 veto, and live `get_photo_style` OSD paint.
- `python3 -B labs/sdk/build.py` (macOS): verifies the shipped `S5UCORE.BIN` reproduces byte-for-byte, and packs both `looks.c` variants plus the rollback test plugin.
- `python3 -B verify.py --arm` (macOS + Unicorn 2.1.4): replays the pinned shipped `S5UCORE.BIN` (using its matching symbol map; when a local compiler output differs, `labs/sdk/build.py` warns and still replays the pinned release binary) — exercising post-init stock callbacks after stack clobbering, rollback after service claim + `arena_alloc`, [comparison.py](comparison.py) (132 synthetic inputs + AREA 14 veto), and [discovery.py](discovery.py).
