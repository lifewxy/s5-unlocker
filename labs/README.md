# S5 Labs

Experiments live here so contributors can test ideas, improve tools, or publish forks without destabilizing the [web installer](https://rileydeacon.github.io/s5-unlocker/) or camera plugin pack. Labs code may change or stop being maintained.

| Project | Start here | Evidence |
| --- | --- | --- |
| [Service SDK reference & replay](sdk/) | Dynamic `arena_alloc` + multi-slot LUT plugin on the [Plugin SDK](../sdk/SDK.md) | Portable C11 host tests and ARM emulation |
| [Plugin examples](plugins/) | Temperature display example | Offline builds |

*(Historical LIMAT colour-matrix research and `cinename` parser notes are archived at tag [`v3.1.1-labs-archive`](https://github.com/rileydeacon/s5-unlocker/tree/v3.1.1-labs-archive/labs).)*

## Run the checks

From the repository root, run `python3 -B verify.py` with Python 3.9+, Node 24 (or macOS JavaScriptCore), and a C11 compiler (`cc` on macOS/Linux, `clang` on Windows; override via `CC`). This verifies release checksums, `.VLT` LUT generators, ARM installer stubs, Web installer + Diagnostics + AREA 14 engine and live-session tests (including 28 Rust-verified golden vectors and both 3.1.0 `.area14` regression fixtures), ELF32 parser tests, and portable `labs/sdk` checks.

| Extra option | Additional checks | Requirements |
| --- | --- | --- |
| `--mac` | Rebuild all camera binaries and archives and compile plugin examples | macOS with Xcode Command Line Tools |
| `--arm` | Service SDK ARM replay | macOS, Xcode CLT, and `unicorn==2.1.4` |

These checks use synthetic inputs or repository fixtures. No camera, mounted card, firmware dump, or network access is required.
