# Contributing & Maintaining S5 Unlocker

Start with a clean checkout and no camera connected. The [web installer](docs/index.html) and [AREA 14](docs/area14/index.html) are plain static sites under `docs/` — no JS bundler, no Rust toolchain, and no private account are needed to edit or test them.

## Repository map

| Area | Path | Check from repository root |
| --- | --- | --- |
| Web installer & Diagnostics | [docs/index.html](docs/index.html), [source/installer/](source/installer/) | `python3 -B verify.py` |
| AREA 14 colour editor | [docs/area14/](docs/area14/) | `python3 -B verify.py` |
| Camera core, plugins & SDK | [sdk/SDK.md](sdk/SDK.md), [source/](source/), [labs/sdk/](labs/sdk/) | `python3 -B source/build.py`, `python3 -B verify.py --arm` |
| Release archives | [tools/rebuild_downloads.py](tools/rebuild_downloads.py) | `python3 -B tools/rebuild_downloads.py` |

## Build a plugin independently

Build any `.S5P` plugin on macOS (Xcode CLT), Linux, or Windows (`arm-none-eabi-gcc` or LLVM `clang` + `ld.lld`):

```sh
python3 -B sdk/pack_s5p.py source/v3/plugins/synchro.c --name synchro --flags 0x11 --out .build/SYNCHRO.S5P
```

Read [sdk/s5p_abi.h](sdk/s5p_abi.h) and [sdk/SDK.md](sdk/SDK.md) before choosing capability flags (`sdk/` is the single canonical location for `s5p_abi.h`, `colour.h`, `v35_services.h`, `colour_port.h`, and `pack_s5p.py`). Ship independent plugins from your own repository with compatibility, conflicts, removal, and support instructions; listing in [community/](community/) is optional.

## Improve the shared project

1. Choose one focused change. Keep feature logic and assets inside plugins where possible.
2. Add or update tests and run `python3 -B verify.py` from the repository root (requires Python 3.9+, Node 24 or macOS JSC, and a C11 compiler; also run `--mac` / `--arm` or `source/build.py --toolchain gcc|llvm` for areas you touch).
3. Submit a pull request stating scope, compatibility, recovery notes, and clearly distinguishing offline simulation from camera hardware observations.
4. Keep experimental work under `labs/`. Never commit customer data, credentials, firmware captures, unlicensed assets, or private footage.

## Packaging & forks

Hosted CI runs portable checks, archive integrity verification, and GCC/LLVM ELF builds on Ubuntu on every push and pull request; the macOS build and ARM replay job is manual (`workflow_dispatch`). Exact byte-for-byte reproduction of the shipped 3.1.1 macOS binaries and ZIPs depends on the local Xcode and Python/zlib versions; different compiler versions can change output bytes without changing behaviour.

- `tools/rebuild_downloads.py` builds `S5U.BIN`, `S5UCORE.BIN`, and the 5 stock `.S5P` plugins from source, generates `VLOG_FC.VLT` and `ARIA_FC.VLT` via [tools/gen_falsecolor_vlts.py](tools/gen_falsecolor_vlts.py), packages camera source separately, and builds the offline site archive (`docs/S5-Unlocker-3.1.1.zip` includes the installer, AREA 14, Diagnostics, and `S5-Plugin-Pack.zip`). By default it verifies byte-for-byte identity against `docs/` and [docs/SHA256SUMS](docs/SHA256SUMS) without modifying `docs/`.
- Pass `--update-docs` only when intentionally updating release files (adding `--allow-pack-change` only when camera binaries themselves are intentionally updated).
- Before distributing a fork under your own name, review public GitHub links and the optional tip-jar link in `docs/`.

## Reporting problems & stewardship

Use the [issue forms](.github/ISSUE_TEMPLATE/) and redact identifying information before attaching diagnostics. For flash-safety or security issues, see [SECURITY.md](SECURITY.md).

S5 Unlocker is designed to outlive any single maintainer. To co-maintain a module (web installer, AREA 14, camera runtime, or Plugin SDK), reproduce its checks, review PRs, and open an issue to coordinate stewardship.
