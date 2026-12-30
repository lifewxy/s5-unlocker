"""Compile unified S5UCORE.BIN and LUT plugin variants into temp storage."""
import hashlib
import importlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile
import zlib

HERE = Path(__file__).resolve().parent
PUB = HERE.parents[1]
PACK = PUB / 'docs/downloads/S5-Plugin-Pack.zip'

S5P_CAP_V35_EXT = 1 << 14

# xcrun nm -n stage2.macho from the reference unified S5UCORE.BIN build.
# Never use another compiler's symbol addresses with the shipped image.
RELEASE_SYMBOLS = {
    's5u_register_bank': 0x07EE8A5E, 's5u_stage_look': 0x07EE9A02,
    's5u_finish_looks': 0x07EE9A72, 's5p_host_init': 0x07EECDC2,
    's5p_host_probe_sd': 0x07EED2C2, 's5p_dispatch_standby_tick': 0x07EED574,
    's5p_dispatch_rec_start': 0x07EED5A2, 's5p_dispatch_rec_frame': 0x07EED5D0,
    's5p_dispatch_rec_stop': 0x07EED5FE, 's5p_dispatch_osd_paint': 0x07EED62C,
    's5u_v35_setup': 0x07EE9EA0, 's5u_v35_dispatch_colour': 0x07EEA01A,
    'cam_v11_install_osd_hook': 0x07EEB5F4, 'cam_v11_osd_dirty_hook': 0x07EE9AAE,
    'cam_v11_osd_flip_hook': 0x07EE9E2C, 's5u_v35_probe_dir_manifest': 0x07EEA0AC,
    'cam_cfs_read_file': 0x07EE8C30,
}


def synthetic_look():
    nodes = struct.pack('<1458I', *(0x10000 + j for j in range(1458)))
    body = bytes([7, 15]) + bytes(6) + nodes
    return struct.pack('<4sHBBII', b'LUT1', 1, 32, 1, len(body), zlib.crc32(body)) + body


def sha(data):
    return hashlib.sha256(data).hexdigest()


FAIL_AFTER_CLAIM_C = r'''
#include "v35_services.h"
#include "colour_port.h"
static int dummy_colour(const void *in, void *out) { (void)in; (void)out; return 0; }
int s5p_plugin_init(const s5p_host_api_t *api, s5p_hooks_t *hooks) {
    const S5uCoreService *core = s5p_v35_query(api, hooks, S5U_SVC_CORE, S5U_SVC_CORE_VER);
    const S5uPortService *colour = s5p_v35_query(api, hooks, COLOUR_TABLE, COLOUR_VERSION);
    if (!core || !core->arena_alloc || !colour || !colour->register_handler) return S5P_ERR_BAD_ABI;
    uint8_t *buf = (uint8_t *)core->arena_alloc(1024u, 16u);
    if (!buf || (((uintptr_t)buf) & 15u) != 0u) return S5P_ERR_OOM;
    buf[0] = 0x5Au;
    buf[1023] = 0xA5u;
    int rc = colour->register_handler(dummy_colour);
    if (rc != S5P_OK) return rc;
    return S5P_ERR_INIT_FAIL;
}
'''


def compile_all(tmp):
    assert __debug__
    sample = synthetic_look()
    with ZipFile(PACK) as z:
        shipped = z.read('S5PLUG/S5UCORE.BIN')
        stock = {Path(f).name: z.read(f) for f in z.namelist() if f.endswith('.S5P')}
        listing = z.read('S5PLUG/LIST.TXT')
    sys.path[:0] = [str(PUB / 'source/v3/core'), str(PUB / 'sdk')]
    builder = importlib.import_module('build_s5u_v11')
    pack = importlib.import_module('pack_s5p')

    def link():
        work = tmp / 'core'
        work.mkdir(exist_ok=True)
        data = builder.build_stage2(work)
        nm = subprocess.check_output(['xcrun', 'nm', '-n', work / 'stage2.macho'], text=True)
        symbols = {parts[2].lstrip('_'): int(parts[0], 16) for line in nm.splitlines()
                   if len(parts := line.split()) == 3 and parts[1] in ('t', 'T', 's', 'S')}
        return data, symbols

    assert sha(shipped) == 'afbc3d98bb24c850e9e808bf031275ecc8b3eec710eb609a63d0ebb69b4bc073'
    rebuilt, symbols = link()
    if rebuilt == shipped:
        assert all(symbols[k] == v for k, v in RELEASE_SYMBOLS.items())
        unified = (rebuilt, symbols)
        print('Unified core reproduced byte-for-byte', sha(shipped))
    else:
        unified = (shipped, RELEASE_SYMBOLS)
        print('Local build differs. Replaying the pinned shipped core', sha(shipped))
    print('Unified core', sha(unified[0]), 'payload', len(unified[0]) - 64,
          'remaining', 23552 - len(unified[0]))

    variants = []
    for tag in ('A', 'B'):
        src = tmp / (tag + '.c')
        src.write_text(('#define ONE_LOOK\n' if tag == 'A' else '') +
                       '#include "' + str(HERE / 'looks.c') + '"\n')
        out = tmp / (tag + '.s5p')
        pack.build_plugin(src, out, 'looks', S5P_CAP_V35_EXT)
        data = out.read_bytes()
        assert len(data) <= 20992
        code, bss = struct.unpack_from('<II', data, 8)
        print(tag, 'file', len(data), 'payload', code, 'static-bss', bss, 'sha256', sha(data))
        variants.append(data)
    assert variants[0] != variants[1]

    fail_src = tmp / 'fail_claim.c'
    fail_src.write_text(FAIL_AFTER_CLAIM_C)
    fail_out = tmp / 'fail_claim.s5p'
    pack.build_plugin(fail_src, fail_out, 'failclaim', S5P_CAP_V35_EXT)

    return unified, stock, listing, sample, variants, fail_out.read_bytes()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as t:
        compile_all(Path(t))
