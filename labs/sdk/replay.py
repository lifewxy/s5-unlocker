"""Offline ARM replay for unified ABI v1 + query_service + dynamic arena_alloc."""
from build import compile_all, sha
from pathlib import Path
import struct
import tempfile
import zlib

if not __debug__:
    raise RuntimeError('Enable assertions')
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_CPU_ARM_CORTEX_A15)

REG = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
MUTABLE = 0x07F06000
HOST = MUTABLE + 0x100
ARENA, SCRATCH, CALL, STACK = 0x22000000, 0x23000000, 0x24000000, 0x25000000
API, PLAT, EVENT, OUTPUT = MUTABLE + 0x1000, MUTABLE + 0x1200, MUTABLE + 0x1400, MUTABLE + 0x1800
CLIP_INFO, OSD_STRUCT, OSD_FB = MUTABLE + 0x2600, MUTABLE + 0x2700, MUTABLE + 0x2800
SERVICE = HOST + 656
STOP = CALL + 1024
CAP = 24576 - 3072
STAMP = b'\x96' * 2920
COLOUR_MINOR = 7


def words(*n):
    return struct.pack('<' + 'I' * len(n), *[v & 0xffffffff for v in n])


class Replay:
    def __init__(self, build, plugins, manifest, looks, enable_colour=1, api_minor=COLOUR_MINOR, drive='B'):
        image, syms = build
        self.syms, self.looks, self.drive = syms, looks, drive
        self.plugins = dict(plugins, **{'LIST.TXT': manifest})
        self.io = 0
        self.api_calls = 0
        self.live_photo_style = 0
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A15)
        core = struct.unpack_from('<I', image, 12)[0] & ~4095
        self.core, self.image = core, image
        for page, size in ((core, 24576), (MUTABLE, 16384), (ARENA, 65536),
                           (SCRATCH, 24576), (CALL, 4096), (STACK - 4096, 4096),
                           (0x08A92000, 4096), (0x08AA8000, 4096), (0x08CC5000, 4096)):
            u.mem_map(page, size)
        # Seed synthetic camera input-state pages read by SYNCHRO standby (input.h).
        u.mem_write(0x08A9288C, struct.pack('<H', 0x1001))  # live view
        u.mem_write(0x08AA82C2, struct.pack('<H', 0))
        u.mem_write(0x08CC54EE, struct.pack('<H', 256))
        u.mem_write(core, image)
        u.mem_protect(core, 24576, UC_PROT_READ | UC_PROT_EXEC)
        self.mock(CALL, self.file)
        self.mock(CALL + 4, self.name)
        self.mock(CALL + 8, self.read)
        self.mock(CALL + 12, self._api_zero)
        self.mock(CALL + 16, self._api_neg)
        self.mock(CALL + 20, self._api_photo_style)
        for symbol in ('s5u_stage_look', 's5u_finish_looks', 's5u_register_bank'):
            self.mock(syms[symbol], lambda *_: 0)
        u.mem_write(API, struct.pack('<IHBB', 1, 0x8012, 0, api_minor) +
                    words(CALL + 17, *([CALL + 13] * 18), CALL + 21))
        u.mem_write(PLAT, words(CALL + 1, 0, 0, 0))
        u.mem_write(STACK - 4096, b'\xa5' * 4096)
        self.call(syms['s5p_host_init'], HOST, ARENA, 65536, ARENA, API)
        if 's5u_v35_setup' in syms:
            self.call(syms['s5u_v35_setup'], HOST, CALL + 5, CALL + 9, enable_colour)
        self.loaded = self.call(syms['s5p_host_probe_sd'], HOST, SCRATCH, CAP, PLAT)
        self.used, self.claims, self.bad, self.error = struct.unpack('<IIIi', u.mem_read(HOST + 12, 16))
        assert self.loaded == (self.claims >> 16) & 255
        assert self.used <= 65536
        self.names = [self.string(HOST + 116 + n * 52) for n in range(self.loaded)]
        # S5uV35Runtime layout: 16 B header + 16 B core_svc + 4 B colour_svc => colour_owner at +36
        self.owner = self.word(SERVICE + 36) if 's5u_v35_setup' in syms else 0
        assert u.mem_read(STACK - 4096, 4096 - 2556) == b'\xa5' * (4096 - 2556)
        assert u.mem_read(core, len(image)) == image
        assert u.mem_read(SCRATCH + CAP, 24576 - CAP) == bytes(24576 - CAP)

    def _api_zero(self, *_):
        self.api_calls += 1
        return 0

    def _api_neg(self, *_):
        self.api_calls += 1
        return -1

    def _api_photo_style(self, *_):
        self.api_calls += 1
        return self.live_photo_style

    def mock(self, addr, fn):
        def hook(u, pc, size, ctx):
            args = [u.reg_read(r) for r in REG]
            r = fn(*args)
            u.reg_write(UC_ARM_REG_R0, r & 0xffffffff)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
        self.u.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr)

    def string(self, where):
        return bytes(self.u.mem_read(where, 64)).split(b'\0')[0].decode('ascii')

    def word(self, where):
        return int.from_bytes(self.u.mem_read(where, 4), 'little')

    def file(self, path, dst, cap, size):
        p = self.string(path)
        if not p.startswith(self.drive + ':\\S5PLUG\\'):
            return -1
        data = self.plugins.get(p.split('\\')[-1])
        if data is None:
            return -1
        if len(data) > cap:
            return -4
        assert SCRATCH <= dst and dst + cap <= SCRATCH + CAP
        if data:
            self.u.mem_write(dst, data)
        self.u.mem_write(size, words(len(data)))
        return 0

    def name(self, folder, i, dst, cap):
        self.io += 1
        assert self.string(folder) == 'LOOK'
        if i >= len(self.looks):
            return 0
        name = self.looks[i][0].encode('ascii') + b'\0'
        if len(name) > cap:
            return -1
        self.u.mem_write(dst, name)
        return 1

    def read(self, folder, i, exact, _):
        self.io += 1
        assert self.string(folder) == 'LOOK' and exact <= CAP - 512
        data = self.looks[i][1]
        if len(data) != exact:
            return 0
        self.u.mem_write(SCRATCH, data)
        return SCRATCH

    def call(self, addr, *args):
        u = self.u
        for reg, v in zip(REG, args):
            u.reg_write(reg, v)
        u.reg_write(UC_ARM_REG_SP, STACK - 8)
        if len(args) > 4:
            u.mem_write(STACK - 8, words(*args[4:]))
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        u.emu_start(addr | 1, STOP, count=16000000)
        assert u.reg_read(UC_ARM_REG_PC) == STOP and u.reg_read(UC_ARM_REG_SP) == STACK - 8
        return u.reg_read(UC_ARM_REG_R0)

    def check(self, style, path, expected=None, vlog=1, free=1):
        assert self.owner and ARENA <= self.owner < ARENA + self.used
        u = self.u
        before = self.io
        u.mem_write(EVENT, bytes([style, path, vlog, free]))
        u.mem_write(OUTPUT - 4, b'left' + STAMP + b'edge')
        result = self.call(self.owner, EVENT, OUTPUT)
        assert self.io == before, 'storage in live callback'
        assert result == int(expected is not None)
        data = STAMP if expected is None else words(expected[16 + path]) + expected[24 + 2916 * path:24 + 2916 * (path + 1)]
        assert u.mem_read(OUTPUT - 4, 2928) == b'left' + data + b'edge'
        assert u.mem_read(self.core, len(self.image)) == self.image
        return bytes(u.mem_read(OUTPUT, 2920)) if result else None

    def verify_post_init_callbacks(self, photo_style=32):
        u = self.u
        self.live_photo_style = photo_style
        # Clobber stack before invoking callbacks to catch any dangling stack pointers (B2).
        u.mem_write(STACK - 2048, b'\xde\xad\xbe\xef' * 510)
        # s5p_clip_info_t with NULL clip_path and is_recording at byte 21.
        clip = struct.pack('<IHHHHIIBB2x', 0, 0x0101, 3840, 2160, 0, 24000, 1001, photo_style, 0)
        u.mem_write(CLIP_INFO, clip)
        u.mem_write(OSD_FB, bytes(32 * 32))
        u.mem_write(OSD_STRUCT, struct.pack('<IHHHBB', OSD_FB, 32, 32, 32, 1, 0))
        calls_before = self.api_calls
        self.call(self.syms['s5p_dispatch_standby_tick'], HOST, CLIP_INFO)
        assert self.api_calls > calls_before, 'expected Synchro standby to call the host API'
        self.call(self.syms['s5p_dispatch_osd_paint'], HOST, OSD_STRUCT, CLIP_INFO)
        # Exercise Gyroflow recording lifecycle callbacks after stack clobbering.
        rec_before = self.api_calls
        u.mem_write(CLIP_INFO + 21, b'\x01')
        self.call(self.syms['s5p_dispatch_rec_start'], HOST, CLIP_INFO)
        self.call(self.syms['s5p_dispatch_rec_frame'], HOST, 0)
        u.mem_write(CLIP_INFO, clip)
        self.call(self.syms['s5p_dispatch_rec_stop'], HOST, CLIP_INFO)
        assert self.api_calls > rec_before, 'expected Gyroflow recording callbacks to invoke persistent host API'
        return bytes(u.mem_read(OSD_FB, 32 * 32))


def test(unified, stock, listing, sample, variants, fail_claim):
    a, b = variants
    supplied = [('Sample_32.BIN', sample)]

    def session(plugin=b, files=supplied, core=unified, **kw):
        return Replay(core, {**stock, 'LOOKS.S5P': plugin}, listing + b'LOOKS.S5P\n', files, **kw)

    base = Replay(unified, stock, listing, [], api_minor=COLOUR_MINOR)
    assert base.loaded == 5 and base.bad == 0 and base.used == 18868 and not base.owner
    base.verify_post_init_callbacks()
    print('Stock pack', base.names, base.used)

    for plugin in variants:
        r = session(plugin)
        assert r.loaded == 6 and r.bad == 0 and r.names[:5] == base.names
        assert r.used < 25000, f'expected dynamic allocation (<25 KiB total), got {r.used}'
        for k in (0, 1):
            r.check(32, k, sample)
        fb = r.verify_post_init_callbacks(photo_style=32)
        assert fb[4 * 32 + 4] == 2
        for style in (0, 10, 30, 31, 33, 39, 40, 255):
            r.check(style, 1)
        r.check(32, 1, vlog=0)
        r.check(32, 1, free=0)
        r.check(32, 2)
        print('PASS five legacy inits + post-init callbacks +', sha(plugin)[:8], 'used', r.used, 'free', 65536 - r.used)

    def fixture(style):
        if style == 32:
            return sample
        d = bytearray(sample)
        d[6] = style
        d[16] = 15
        d[24] = style
        d[-4] = style
        d[12:16] = words(zlib.crc32(d[16:]))
        return bytes(d)

    many = [(f'test_{i}.BIN', fixture(i)) for i in range(31, 40)]
    for plugin in variants:
        m = session(plugin, many, drive='A')
        assert m.loaded == 6 and m.bad == 0
        for style in range(31, 40):
            for path in (0, 1):
                m.check(style, path, fixture(style) if plugin == b or style == 32 else None)
    print('PASS update A to B, 9 styles x 2 tables, dynamic arena_alloc, no callback file I/O')

    import comparison, discovery
    comparison.camera_hook_cases(Replay, unified, stock, listing, b, many)
    discovery.check(Replay, unified, stock, listing, b, supplied)

    r_fail = Replay(unified, {**stock, 'FAIL.S5P': fail_claim}, listing + b'FAIL.S5P\n', supplied)
    assert r_fail.loaded == 5 and r_fail.bad == 1 and r_fail.used == base.used and not r_fail.owner
    assert r_fail.u.mem_read(ARENA + r_fail.used, 65536 - r_fail.used) == bytes(65536 - r_fail.used)
    r_recover = Replay(unified, {**stock, 'FAIL.S5P': fail_claim, 'LOOKS.S5P': b},
                       listing + b'FAIL.S5P\nLOOKS.S5P\n', supplied)
    assert r_recover.loaded == 6 and r_recover.bad == 1 and r_recover.owner != 0
    r_recover.check(32, 1, sample)
    print('PASS rollback after service claim + 16B-aligned arena_alloc releases port and memory for next plugin')

    r = session(enable_colour=0)
    assert r.names == base.names and r.used == base.used and r.error == -3 and not r.owner and not r.io

    corrupt = bytearray(sample)
    corrupt[-1] ^= 1

    def changed(index, value):
        f = bytearray(sample)
        f[index] = value
        f[12:16] = words(zlib.crc32(f[16:]))
        return bytes(f)

    for files in ([], supplied * 2, [('z_30.BIN', sample)], [('mismatch_31.BIN', sample)],
                  [('x_32.BIN', sample[:-1])], [('x_32.BIN', bytes(corrupt))],
                  [('x_32.BIN', changed(16, 9))], [('x_32.BIN', changed(27, 1))],
                  [('x_32.BIN', changed(0, 0))], supplied * 129):
        r = session(files=files)
        assert r.bad == 1 and not r.owner and r.names == base.names and r.used == base.used
        assert r.u.mem_read(ARENA + r.used, 65536 - r.used) == bytes(65536 - r.used)

    dup = session(files=many + supplied)
    dup.check(32, 0)
    dup.check(33, 0, fixture(33))
    print('PASS unsupported contracts, corrupt files, duplicates, rollback and untouched fallback')

    def rename(data, name):
        return data[:28] + name.ljust(16, b'\0') + data[44:]

    files = {**stock, 'A.S5P': a, 'B.S5P': rename(b, b'other')}
    r = Replay(unified, files, b'A.S5P\nB.S5P\n' + listing, many)
    assert r.loaded == 6 and r.bad == 1 and r.error == -7 and r.names[1:] == base.names
    r.check(32, 1, sample)
    r.check(31, 1)
    bad = Replay(unified, files, b'A.S5P\nB.S5P\n' + listing, many[:1])
    assert bad.loaded == 6 and bad.bad == 1 and bad.names[0] == 'other'
    bad.check(31, 1, fixture(31))
    print('PASS exclusive owner, failed owner releases claim, changed load order')

    broken = b[:-1] + bytes([b[-1] ^ 1])
    for data, code in [(broken, -5), (b[:12] + words(65536) + b[16:], -8)]:
        r = session(data)
        assert not r.owner and r.error == code and r.used == base.used

    # Regression checks for 3.2 hotfix: LIST.TXT fail-closed + empty-cave hook guard.
    for bad_list in (b'', b'A' * 513):
        optout = Replay(unified, stock, bad_list, [])
        assert optout.loaded == 0 and optout.bad == 0 and optout.used == 0

    probe = Replay(unified, stock, b'', [])
    u = probe.u
    for page, size in ((0x0640F000, 8192), (0x06426000, 4096), (0x065D3000, 4096),
                       (0x070DD000, 4096), (0x07289000, 4096)):
        u.mem_map(page, size)
    probe.mock(0x0640FF76, lambda *_: 0)
    probe.mock(0x06410026, lambda *_: 0)
    def parse_ok(_pat, drv_ptr, *_):
        u.mem_write(drv_ptr, words(1))
        return 0
    probe.mock(0x06426DA6, parse_ok)
    find_rc = [0xA401]
    probe.mock(0x065D3C72, lambda *_: find_rc[0])
    probe.mock(0x065D3D62, lambda *_: 0)

    plat_cfs = PLAT + 64
    u.mem_write(plat_cfs, words(probe.syms['cam_cfs_read_file'] | 1, 0, 0, 0))
    u.mem_write(OUTPUT, words(99))
    assert probe.call(probe.syms['s5u_v35_probe_dir_manifest'], ord('B'), SCRATCH, 512, OUTPUT, plat_cfs) == 1
    assert probe.word(OUTPUT) == 0
    find_rc[0] = 0xA405
    assert probe.call(probe.syms['s5u_v35_probe_dir_manifest'], ord('B'), SCRATCH, 512, OUTPUT, plat_cfs) == 0

    rt = MUTABLE + 0x314
    u.mem_write(rt + 49, b'\x01\x00')
    u.mem_write(0x070DD1A0, words(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF))
    u.mem_write(0x07289598, words(0xFE06F653))  # flip site already patched, cave still empty
    u.mem_write(0x072899A6, words(0x47705450))  # dirty site stock
    probe.call(probe.syms['cam_v11_install_osd_hook'], rt)
    assert u.mem_read(rt + 50, 1)[0] == 0x01 and probe.word(0x070DD1A8) == 0xFFFFFFFF
    assert probe.word(0x072899A6) == 0xBBFBF653 and probe.word(0x070DD1A0) == 0xF000F8DF

    u.mem_write(rt + 49, b'\x01\x00')
    u.mem_write(0x070DD1A0, words(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF))
    u.mem_write(0x07289598, words(0xFE8CF7FF))  # flip site stock
    u.mem_write(0x072899A6, words(0x47705450))  # dirty site stock
    probe.call(probe.syms['cam_v11_install_osd_hook'], rt)
    assert u.mem_read(rt + 50, 1)[0] == 0x03
    assert probe.word(0x070DD1A0) == 0xF000F8DF and probe.word(0x070DD1A8) == 0xF000F8DF
    print('PASS payload integrity, memory limit, and 3.2 hotfix ARM regressions. Unified core', sha(unified[0]))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(*compile_all(Path(tmp)))
