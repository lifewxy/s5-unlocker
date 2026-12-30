"""Check the source tree without opening a camera, a card or a browser."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile
from tools.rebuild_downloads import PACK, SITE, package_downloads

ROOT = Path(__file__).resolve().parent
PY = (sys.executable, '-B')


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def portable():
    for line in (ROOT / 'docs/SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, name = line.split(maxsplit=1)
        if hashlib.sha256((ROOT / 'docs' / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Failed release checksum for {name}')
    print('PASS stable download checksums', flush=True)

    # Check the actual release on every platform, regardless of compiler or ZIP compression.
    pack = (SITE / PACK).read_bytes()
    if hashlib.sha256(pack).hexdigest() != 'a0199564824fd745654fbecf7af608b67e1caff44a28ab70529e1122f36f296a':
        raise ValueError('Camera pack differs from the shipped release')
    for name, data in package_downloads(pack).items():
        if name == PACK:
            continue
        with ZipFile(SITE / name) as actual, ZipFile(BytesIO(data)) as expected:
            if actual.namelist() != expected.namelist() or any(
                    actual.read(f) != expected.read(f) for f in expected.namelist()):
                raise ValueError(f'{name} contents differ from the source tree')
    print('PASS plugin pack and all offline and source archive members', flush=True)

    # Ensure single canonical SDK headers (no stale duplicates)
    for rel in ('source/v3/plugins/s5p_abi.h', 'source/v3/plugins/pack_s5p.py', 'source/v3/plugins/colour.h',
                'source/v3/plugins/paired.h', 'labs/plugins/cinename/s5p_abi.h',
                'labs/sdk/v35_services.h', 'labs/sdk/colour_port.h',
                'labs/sdk/runtime.h', 'labs/sdk/s5_camera_hooks.h'):
        if (ROOT / rel).exists():
            raise ValueError(f'Unexpected duplicate {rel}')

    run(*PY, 'tools/gen_falsecolor_vlts.py', '--verify')
    run(*PY, 'source/installer/stubs.py', '--verify')
    run(*PY, 'tools/test_web_installer.py')
    run(*PY, 'tools/test_area14.py')
    run(*PY, 'labs/check.py')


def camera_build():
    run(*PY, 'tools/rebuild_downloads.py')
    output = ROOT / 'source/.build/v3/v11'
    expected = {'S5U.BIN', 'S5UCORE.BIN', 'AREA14.S5P', 'ARIA.S5P',
                'GYROFLOW.S5P', 'FALSECLR.S5P', 'SYNCHRO.S5P'}
    with ZipFile(ROOT / 'docs/downloads/S5-Plugin-Pack.zip') as pack:
        for name in pack.namelist():
            if name.endswith(('.BIN', '.S5P')):
                file = Path(name).name
                expected.remove(file)
                if (output / file).read_bytes() != pack.read(name):
                    raise ValueError(f'{file} differs from the stable pack. Check compiler version.')
    if expected:
        raise ValueError(f'Missing camera files {expected}')
    print('PASS 7 stable camera files matched byte for byte', flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        run(*PY, 'sdk/pack_s5p.py', 'labs/plugins/temp.c', '--name', 'temp',
            '--flags', '1', '--out', str(Path(tmp) / 'temp.S5P'))
    run(*PY, 'labs/sdk/build.py')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mac', action='store_true', help='also rebuild camera binaries and examples')
    parser.add_argument('--arm', action='store_true', help='optional macOS SDK replay with Unicorn')
    args = parser.parse_args()
    portable()
    if args.mac:
        camera_build()
    if args.arm:
        run(*PY, 'labs/sdk/replay.py')
    print('PASS requested checks')
