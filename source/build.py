"""Rebuild S5 Unlocker camera files on macOS, Linux, or Windows."""
import argparse
import subprocess
import sys
from pathlib import Path

PLUGINS = [
    ("aria", 8192, "ARIA"),
    ("bayer16", 4096, "AREA14"),
    ("falseclr", 64, "FALSECLR"),
    ("gyroflow", 2, "GYROFLOW"),
    ("synchro", 17, "SYNCHRO"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Rebuild S5 Unlocker camera binaries")
    ap.add_argument("--toolchain", choices=("auto", "macos", "gcc", "llvm"), default="auto")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    sdk_pack = root.parent / "sdk" / "pack_s5p.py"

    def run(*cmd):
        subprocess.run([sys.executable, "-B", *cmd], cwd=root, check=True)

    run("v3/core/build_s5u_v11.py", "--toolchain", args.toolchain)
    out = root / ".build/v3/v11"
    for source, flags, name in PLUGINS:
        run(
            str(sdk_pack),
            "v3/plugins/" + source + ".c",
            "--name",
            source,
            "--flags",
            str(flags),
            "--toolchain",
            args.toolchain,
            "--out",
            str(out / (name + ".S5P")),
        )
    print("Camera binaries in", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
