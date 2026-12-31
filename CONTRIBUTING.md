# Contributing to S5 Unlocker

Start with a clean checkout and no camera connected. Both [docs/index.html](docs/index.html) (the web installer) and [docs/area14/](docs/area14/) (AREA 14) are plain static files with zero build step.

## Repository map

| Area | Path | Check from repository root |
| --- | --- | --- |
| Web installer & Diagnostics | [docs/index.html](docs/index.html), [docs/diagnostics.html](docs/diagnostics.html), [source/installer/](source/installer/) | `python3 -B verify.py` |
| AREA 14 web editor | [docs/area14/](docs/area14/) | `python3 -B verify.py` |
| Camera core, plugins & SDK | [sdk/SDK.md](sdk/SDK.md), [source/](source/), [labs/sdk/](labs/sdk/) | `python3 -B source/build.py`, `python3 -B verify.py --arm` |
| Release archives | [tools/rebuild_downloads.py](tools/rebuild_downloads.py) | `python3 -B tools/rebuild_downloads.py` |

To build standalone `.S5P` plugins, follow [sdk/SDK.md](sdk/SDK.md) (`sdk/` is the single canonical home for `s5p_abi.h`, `colour.h`, `v35_services.h`, `colour_port.h`, and `pack_s5p.py`).

## Verification

Run `python3 -B verify.py` from the repository root (requires Python 3.9+, Node 24 or macOS JavaScriptCore, and a C11 compiler). Add `--mac` on macOS to rebuild and check all camera binaries and archives, or `--arm` (with Unicorn 2.1.4) to run the ARMv7-R SDK replay.

CI runs portable checks, archive verification, and GCC/LLVM ELF builds on Ubuntu on every push and pull request; the macOS build and ARM replay job runs manually via `workflow_dispatch`. Byte-for-byte reproduction of the shipped macOS binaries depends on local Xcode and Python/zlib versions.

## Pull requests & packaging

1. Keep each change focused; place new camera features inside `.S5P` plugins rather than the shared core when possible.
2. Add or update offline checks, state compatibility and recovery impact in your PR, and clearly distinguish offline emulation from physical camera tests.
3. Keep experimental work under `labs/`. Never commit personal data, credentials, firmware dumps, or private media.
4. `tools/rebuild_downloads.py` builds the camera files and regenerates `.VLT` LUTs from source, then verifies byte identity against `docs/` and [docs/SHA256SUMS](docs/SHA256SUMS) without modifying files. Pass `--update-docs` (and `--allow-pack-change` if camera binaries changed) only when intentionally refreshing release archives.
5. If distributing a fork, review public GitHub URLs and tip links under `docs/`.

For bug reports, redact identifying data in diagnostics before attaching; for flash-safety or security reports, see [SECURITY.md](SECURITY.md).
