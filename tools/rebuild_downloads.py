"""Rebuild the three stable ZIPs locally from source.

By default verifies rebuilt ZIPs byte-for-byte against docs/ and docs/SHA256SUMS
without modifying docs/. Pass --update-docs to intentionally refresh docs/ archives
and docs/SHA256SUMS (S5-Plugin-Pack.zip is protected from accidental changes unless
--allow-pack-change is also specified).
"""
import argparse
import hashlib
import io
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from gen_falsecolor_vlts import generate_all as generate_vlts

SITE = ROOT / 'docs'
PACK = 'downloads/S5-Plugin-Pack.zip'
SOURCE = 'downloads/S5-Unlocker-3.1.1-camera-source.zip'
OFFLINE = 'S5-Unlocker-3.1.1.zip'
OUTPUT = ROOT / '.build/downloads'
# Only explicitly named inputs can enter a release, even in a dirty working tree.
INPUTS = {
    '': 'LICENSE',
    'sdk': 'SDK.md colour.h colour_port.h pack_s5p.py s5p_abi.h v35_services.h',
    'source': 'build.py',
    'source/installer': 'mf24.S stubs.py',
    'source/v3/core': ('build_s5u_v11.py colour_engine.h live.h look_bank.h look_save.h '
                       'look_stages.h paired.h relative.h s5_camera_hooks.h s5u_abi.h '
                       's5u_entry.c s5u_stage1.c save_live.h stage.s stage2.s '
                       'v35_runtime.h'),
    'source/v3/loader': 'pack_s5u.py',
    'source/v3/plugins': ('aria.c bayer16.c falseclr.c gyroflow.c input.h mode.h '
                          'relative.h s5p_host.c s5p_host.h synchro.c'),
    'tools': 'gen_falsecolor_vlts.py',
}
WEB = (
    'LICENSE',
    'area-14-preview.png',
    'area14/app.js',
    'area14/engine.js',
    'area14/index.html',
    'area14/theme.css',
    'area14/vt323.ttf',
    'diagnostics.html',
    'downloads/index.html',
    'index.html',
    'plugins.html',
    'troubleshooting.html',
)
PLUGINS = ('ARIA', 'AREA14', 'FALSECLR', 'GYROFLOW', 'SYNCHRO')


def archive(files):
    buf = io.BytesIO()
    with ZipFile(buf, 'w') as output:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2026, 12, 24, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)
    return buf.getvalue()


def build():
    subprocess.run([sys.executable, '-B', 'source/build.py'], cwd=ROOT, check=True)
    compiled = ROOT / 'source/.build/v3/v11'
    pack = {
        'S5U.BIN': (compiled / 'S5U.BIN').read_bytes(),
        'S5PLUG/S5UCORE.BIN': (compiled / 'S5UCORE.BIN').read_bytes(),
        'S5PLUG/LIST.TXT': ''.join(n + '.S5P\n' for n in PLUGINS).encode('ascii'),
    }
    for plugin in PLUGINS:
        name = plugin + '.S5P'
        pack['S5PLUG/' + name] = (compiled / name).read_bytes()
    pack.update(generate_vlts())
    return package_downloads(archive(pack))


def package_downloads(camera_pack):
    src = {
        (Path(folder) / name).as_posix(): (ROOT / folder / name).read_bytes()
        for folder, names in INPUTS.items()
        for name in names.split()
    }
    results = {PACK: camera_pack, SOURCE: archive(src)}
    web = {name: (SITE / name).read_bytes() for name in WEB}
    # The offline archive omits links to its own enclosing ZIP and the separate camera-source ZIP.
    dl_page = 'downloads/index.html'
    self_link = ('<a href="../S5-Unlocker-3.1.1.zip" download>'
                 'Offline installer and pack ↓</a> · ').encode('utf-8')
    if web[dl_page].count(self_link) != 1:
        raise ValueError('Review the offline navigation link in downloads/index.html')
    web[dl_page] = web[dl_page].replace(self_link, b'')

    src_dl_link = ('<p><a href="S5-Unlocker-3.1.1-camera-source.zip" download>'
                   'Camera source and SDK ↓</a></p>').encode('utf-8')
    if web[dl_page].count(src_dl_link) != 1:
        raise ValueError('Review the camera-source link in downloads/index.html')
    web[dl_page] = web[dl_page].replace(src_dl_link, b'')

    src_idx_link = ('<a href="downloads/S5-Unlocker-3.1.1-camera-source.zip" download>'
                    'Camera source and SDK ↓</a> · ').encode('utf-8')
    if web['index.html'].count(src_idx_link) != 1:
        raise ValueError('Review the camera-source link in index.html')
    web['index.html'] = web['index.html'].replace(src_idx_link, b'')

    offline_files = {**web, PACK: results[PACK]}
    _verify_offline_relative_links(offline_files)
    # Offline installer ZIP bundles the web app, AREA 14, Diagnostics, and S5-Plugin-Pack.zip
    # (camera source stays in its own standalone developer download).
    results[OFFLINE] = archive(offline_files)
    return results


def _verify_offline_relative_links(files: dict[str, bytes]) -> None:
    """Verify every relative HTML href/src and CSS url(...) resolves to a file inside the ZIP."""
    html_re = re.compile(r'''(?:href|src)=["']([^"']+)["']''')
    css_re = re.compile(r'''url\(\s*["']?([^"')]+?)["']?\s*\)''')
    for page, raw in files.items():
        if page.endswith('.html'):
            targets = html_re.findall(raw.decode('utf-8'))
        elif page.endswith('.css'):
            targets = css_re.findall(raw.decode('utf-8'))
        else:
            continue
        base_dir = posixpath.dirname(page)
        for target in targets:
            if target.startswith(('http://', 'https://', '#', 'mailto:', 'data:', 'javascript:')):
                continue
            clean = target.split('#', 1)[0].split('?', 1)[0]
            if not clean:
                continue
            resolved = posixpath.normpath(posixpath.join(base_dir, clean))
            if resolved not in files:
                raise ValueError(f'Broken relative link in offline ZIP: {page} -> {target} (resolved {resolved})')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--update-docs', action='store_true',
                    help='Write rebuilt ZIPs and updated SHA256SUMS into docs/')
    ap.add_argument('--allow-pack-change', action='store_true',
                    help='Allow S5-Plugin-Pack.zip bytes to differ when using --update-docs')
    args = ap.parse_args()

    results = build()
    for name, data in results.items():
        path = OUTPUT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    if args.update_docs:
        if not args.allow_pack_change and results[PACK] != (SITE / PACK).read_bytes():
            raise SystemExit(
                f'Refusing to change {PACK} without --allow-pack-change. Inspect {OUTPUT}.'
            )
        lines = []
        for name in (OFFLINE, PACK, SOURCE):
            data = results[name]
            (SITE / name).write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            lines.append(f'{digest}  {name}')
            print('UPDATED', name, digest)
        (SITE / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='ascii')
        return 0

    expected = {name: digest for digest, name in
                (line.split() for line in (SITE / 'SHA256SUMS').read_text().splitlines())}
    if expected.keys() != results.keys():
        raise SystemExit('Unexpected release manifest')
    for name, data in results.items():
        if hashlib.sha256(data).hexdigest() != expected[name] or data != (SITE / name).read_bytes():
            raise SystemExit(f'Rebuilt {name} differs from the stable release. Inspect {OUTPUT}.')
        print('PASS byte-identical', name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
