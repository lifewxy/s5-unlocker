#!/usr/bin/env python3
"""Offline unit tests for the web installer, diagnostics page, version archive, and ELF packer.

Zero hardware I/O. Uses Node when available (inside an isolated browser-like vm context
without CommonJS globals), falling back to macOS JavaScriptCore (`jsc`).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk"))
sys.path.insert(0, str(ROOT / "source" / "v3" / "core"))

import pack_s5p
import build_s5u_v11


def find_js_engine() -> tuple[str, list[str]] | None:
    node = shutil.which("node")
    if node:
        try:
            r = subprocess.run([node, "--version"], capture_output=True, text=True, check=False)
            if r.returncode == 0:
                return ("node", [node])
        except OSError:
            pass
    jsc = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
    if jsc.exists():
        return ("jsc", [str(jsc)])
    return None


def test_html_and_copy_invariants() -> None:
    index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    dl_html = (ROOT / "docs" / "downloads" / "index.html").read_text(encoding="utf-8")
    vers_html = (ROOT / "docs" / "versions.html").read_text(encoding="utf-8")
    diag_html = (ROOT / "docs" / "diagnostics.html").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    # No commercial checkout, personal support mailto, stale toggle, or price copy in active docs
    forbidden_patterns = (
        re.compile(r"workers\.dev/buy", re.I),
        re.compile(r"mailto:[^\"'\s>]+@", re.I),
        re.compile(r"\$\d+\.\d{2}"),
        re.compile(r"Select SD support", re.I),
        re.compile(r"sold separately", re.I),
    )
    for label, text in (
        ("docs/index.html", index_html),
        ("docs/downloads/index.html", dl_html),
        ("docs/diagnostics.html", diag_html),
        ("README.md", readme),
    ):
        for pat in forbidden_patterns:
            m = pat.search(text)
            assert m is None, f"{label} matched forbidden pattern {pat.pattern!r}: {m.group(0)!r}"

    # Required DOM elements wired to JS event handlers in docs/index.html
    for req_id in (
        "copyBuildBtn",
        "buildCmd",
        "copyBuildStatus",
        "faq-windows-zadig",
        "faq-linux-udev",
        "faq-always-on",
        "viewRamArmed",
    ):
        assert f'id="{req_id}"' in index_html, f"docs/index.html missing id={req_id!r}"

    # All internal #anchor hrefs in docs/index.html resolve to an element id or router route/topic
    ids = set(re.findall(r'id="([^"]+)"', index_html))
    faq_short = {i[4:] for i in ids if i.startswith("faq-")}
    router_routes = {"unlock", "start", "setup", "customize", "area14", "help"}
    router_topics = set(re.findall(r"\['([A-Za-z0-9_-]+)',\s*\$\(", index_html))
    valid_anchors = ids | faq_short | router_routes | router_topics
    for href in set(re.findall(r'href="#([^"]+)"', index_html)):
        assert href in valid_anchors, f"dangling anchor #{href} in docs/index.html"

    # Linux udev rule uses systemd seat uaccess (not world-writable MODE="0666")
    assert 'TAG+="uaccess"' in index_html and 'MODE="0666"' not in index_html

    # versions.html has interactive index list fallback for bare visits
    assert "renderList" in vers_html, "docs/versions.html missing list index renderer"
    assert "DiagnosticReport" in diag_html and "DiagnosticScan" in diag_html
    print("PASS HTML integrity and copy invariants")


def _make_synthetic_arm_elf(
    base: int,
    text_bytes: bytes,
    rodata_bytes: bytes,
    bss_size: int,
    sym_name: bytes,
    sym_offset: int,
    *,
    sym_info: int = 0x12,  # STB_GLOBAL | STT_FUNC
    sym_thumb: bool = True,
    sym_shndx: int = 1,
    rodata_gap: int = 0,
    corrupt_text_off: int | None = None,
) -> bytes:
    """Build a minimal little-endian ARM32 ET_EXEC ELF binary for unit tests."""
    strtab = b"\x00" + sym_name + b"\x00"
    sym_val = (base + sym_offset) | (1 if sym_thumb else 0)
    symtab = struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0) + struct.pack(
        "<IIIBBH", 1, sym_val, 4, sym_info, 0, sym_shndx
    )

    off_text = 52
    off_rodata = (off_text + len(text_bytes) + 3) & ~3
    off_symtab = (off_rodata + len(rodata_bytes) + 3) & ~3
    off_strtab = (off_symtab + len(symtab) + 3) & ~3
    shoff = (off_strtab + len(strtab) + 3) & ~3

    rodata_addr = ((base + len(text_bytes) + 3) & ~3) + rodata_gap
    bss_addr = (rodata_addr + len(rodata_bytes) + 3) & ~3

    text_file_off = off_text if corrupt_text_off is None else corrupt_text_off
    shdrs = [
        struct.pack("<10I", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        struct.pack("<10I", 0, 1, 0x6, base, text_file_off, len(text_bytes), 0, 0, 4, 0),
        struct.pack("<10I", 0, 1, 0x2, rodata_addr, off_rodata, len(rodata_bytes), 0, 0, 4, 0),
    ]
    if bss_size:
        shdrs.append(struct.pack("<10I", 0, 8, 0x3, bss_addr, off_symtab, bss_size, 0, 0, 4, 0))
    strtab_idx = len(shdrs) + 1
    shdrs.append(struct.pack("<10I", 0, 2, 0, 0, off_symtab, len(symtab), strtab_idx, 1, 4, 16))
    shdrs.append(struct.pack("<10I", 0, 3, 0, 0, off_strtab, len(strtab), 0, 0, 1, 0))

    ident = b"\x7fELF\x01\x01\x01" + b"\x00" * 9
    ehdr = struct.pack(
        "<16sHHIIIIIHHHHHH",
        ident, 2, 40, 1, sym_val, 0, shoff, 0, 52, 0, 0, 40, len(shdrs), 0
    )
    buf = bytearray(ehdr)
    buf.extend(text_bytes)
    buf.extend(bytes(off_rodata - len(buf)))
    buf.extend(rodata_bytes)
    buf.extend(bytes(off_symtab - len(buf)))
    buf.extend(symtab)
    buf.extend(bytes(off_strtab - len(buf)))
    buf.extend(strtab)
    buf.extend(bytes(shoff - len(buf)))
    for sh in shdrs:
        buf.extend(sh)
    return bytes(buf)


def _expect_value_error(fn, label: str) -> None:
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(f"Expected ValueError for {label}")


def test_elf_parsers_and_asm_converter() -> None:
    # 1. Valid plugin ELF two-base relocation extraction + .symtab lookup
    def mk_plugin_elf(base: int) -> bytes:
        text = struct.pack("<II", 0x47702000, base + 8)
        rodata = struct.pack("<I", 0x12345678)
        return _make_synthetic_arm_elf(base, text, rodata, bss_size=12, sym_name=b"s5p_plugin_init", sym_offset=0)

    elf_a = mk_plugin_elf(pack_s5p.BASE_A)
    elf_b = mk_plugin_elf(pack_s5p.BASE_B)
    orig_a, buf_a, bss_a = pack_s5p.extract_elf_flat(elf_a, pack_s5p.BASE_A)
    orig_b, buf_b, bss_b = pack_s5p.extract_elf_flat(elf_b, pack_s5p.BASE_B)
    assert (orig_a, orig_b, bss_a, bss_b) == (pack_s5p.BASE_A, pack_s5p.BASE_B, 12, 12)
    entry_off = pack_s5p.find_elf_entry_offset(elf_a, orig_a, payload_len=len(buf_a))
    assert entry_off == 0
    payload, relocs = pack_s5p.diff_relocations(orig_a, buf_a, buf_b)
    assert relocs == [1]
    assert struct.unpack_from("<III", payload, 0) == (0x47702000, 8, 0x12345678)

    # 2. Negative ELF32 validation tests (malformed offsets, non-Thumb, non-FUNC, non-exec, huge gap)
    bad_arm_entry = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 0, sym_thumb=False
    )
    _expect_value_error(lambda: pack_s5p.find_elf_entry_offset(bad_arm_entry, pack_s5p.BASE_A, 8), "even ARM entry")

    bad_data_sym = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 0, sym_info=0x11
    )
    _expect_value_error(lambda: pack_s5p.find_elf_entry_offset(bad_data_sym, pack_s5p.BASE_A, 8), "STT_OBJECT entry")

    bad_rodata_sec = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 4, sym_shndx=2
    )
    _expect_value_error(lambda: pack_s5p.find_elf_entry_offset(bad_rodata_sec, pack_s5p.BASE_A, 8), "non-exec entry")

    bad_oob_entry = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 64
    )
    _expect_value_error(lambda: pack_s5p.find_elf_entry_offset(bad_oob_entry, pack_s5p.BASE_A, 8), "OOB entry")

    huge_gap = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 0, rodata_gap=2 * 1024 * 1024
    )
    _expect_value_error(lambda: pack_s5p.extract_elf_flat(huge_gap, pack_s5p.BASE_A), "huge address gap")

    outside_sec = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 0, b"s5p_plugin_init", 4, sym_shndx=1
    )
    _expect_value_error(
        lambda: pack_s5p.find_elf_entry_offset(outside_sec, pack_s5p.BASE_A, 8),
        "entry address outside declared section",
    )

    huge_bss = _make_synthetic_arm_elf(
        pack_s5p.BASE_A, b"\x70\x47\x00\xbf", b"\x00\x00\x00\x00", 2 * 1024 * 1024, b"s5p_plugin_init", 0
    )
    _expect_value_error(lambda: pack_s5p.extract_elf_flat(huge_bss, pack_s5p.BASE_A), "huge BSS span")

    # 3. Core ELF section extraction (enforces skip_prefix zeros and rejects past-EOF offsets)
    stage_elf = _make_synthetic_arm_elf(
        build_s5u_v11.STAGE1_PART,
        b"\x00" * 0x20 + b"\x70\x47\x00\xbf",
        b"OK\x00\x00",
        bss_size=0,
        sym_name=b"s5u_stage",
        sym_offset=0x20,
    )
    flat = build_s5u_v11.extract_elf_sections(
        stage_elf, build_s5u_v11.STAGE1_PART, build_s5u_v11.STAGE1_LIMIT, skip_prefix=0x20
    )
    assert flat == b"\x70\x47\x00\xbfOK\x00\x00"

    # Thumb address inside .text, but two bytes past the packed entry.
    wrong_entry = bytearray(stage_elf)
    struct.pack_into("<I", wrong_entry, 24, build_s5u_v11.STAGE1_PART + 0x23)
    _expect_value_error(
        lambda: build_s5u_v11.extract_elf_sections(
            wrong_entry, build_s5u_v11.STAGE1_PART, build_s5u_v11.STAGE1_LIMIT, skip_prefix=0x20
        ),
        "core entry differs from packed entry",
    )

    eof_elf = _make_synthetic_arm_elf(
        build_s5u_v11.STAGE1_PART,
        b"\x00" * 0x20 + b"\x70\x47\x00\xbf",
        b"OK\x00\x00",
        bss_size=0,
        sym_name=b"s5u_stage",
        sym_offset=0x20,
        corrupt_text_off=0xFFFF,
    )
    _expect_value_error(
        lambda: build_s5u_v11.extract_elf_sections(
            eof_elf, build_s5u_v11.STAGE1_PART, build_s5u_v11.STAGE1_LIMIT, skip_prefix=0x20
        ),
        "ELF section offset past EOF",
    )

    even_core_entry = _make_synthetic_arm_elf(
        build_s5u_v11.STAGE1_PART,
        b"\x00" * 0x20 + b"\x70\x47\x00\xbf",
        b"OK\x00\x00",
        bss_size=0,
        sym_name=b"s5u_stage",
        sym_offset=0x20,
        sym_thumb=False,
    )
    _expect_value_error(
        lambda: build_s5u_v11.extract_elf_sections(
            even_core_entry, build_s5u_v11.STAGE1_PART, build_s5u_v11.STAGE1_LIMIT, skip_prefix=0x20
        ),
        "even non-Thumb core entry",
    )

    # 4. Mach-O -> ELF startup/trampoline assembly translator
    s2 = (ROOT / "source" / "v3" / "core" / "stage2.s").read_text(encoding="ascii")
    s2_elf = build_s5u_v11.macho_asm_to_elf(s2)
    assert ".syntax unified" in s2_elf
    assert ".thumb_func" in s2_elf
    assert "bl s5u_entry" in s2_elf
    assert "_s5u_stage2" not in s2_elf and "_cam_shs1_hook_asm" not in s2_elf
    print("PASS ELF32 extractors, negative bounds, symtab lookup, and assembly converter")


def test_web_installer_and_diagnostics_js() -> None:
    engine = find_js_engine()
    if engine is None:
        if os.environ.get("CI"):
            raise SystemExit("FAIL: no JavaScript engine (node or jsc) available in CI")
        print("SKIP JS runtime tests (neither node nor jsc available)")
        return
    kind, cmd = engine

    index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    diag_html = (ROOT / "docs" / "diagnostics.html").read_text(encoding="utf-8")

    m_start = re.search(r"const Profiles = \(\(\) => \{", index_html)
    m_end = re.search(r"// Canonical S5 Unlocker 3\.2 wizard UI bindings", index_html)
    assert m_start and m_end, "Could not locate installer JS module bounds"
    installer_js = index_html[m_start.start() : m_end.start()]

    d_start = re.search(r"const DiagnosticReport = \(\(\) => \{", diag_html)
    d_end = re.search(r"const UsbLifecycle = \(\(\) => \{", diag_html)
    assert d_start and d_end, "Could not locate diagnostics JS module bounds"
    diag_js = diag_html[d_start.start() : d_end.start()]

    browser_payload = f"""
const _assert = (cond, msg) => {{ if (!cond) throw new Error('ASSERT FAIL: ' + msg); }};
{installer_js}
{diag_js}

// 0. Browser-like global isolation (atob present; CommonJS/Node globals absent)
_assert(typeof atob === 'function', 'atob must be available in browser-like context');
_assert(typeof require === 'undefined' && typeof module === 'undefined' && typeof process === 'undefined' && typeof Buffer === 'undefined',
  'CommonJS/Node globals must be absent in browser-like context');

// 1. Profiles & feature options
const defaultState = Profiles.defaultState();
const val = Profiles.validateState(defaultState);
_assert(val.valid === true && val.errors.length === 0, 'defaultState must validate cleanly');
const opts = Profiles.selectedProfile(defaultState);
const pb2 = Pb2Builder.buildPostboot2V24HybridImage(opts);
_assert(pb2.length === 16384, 'hybrid postboot2 must be 16384 bytes');
_assert(Pb2Builder.isDirtyMarker(PB2_DATA.constants.DIRTY_MARKER_VAL) === true, 'isDirtyMarker true on marker');
_assert(Pb2Builder.isDirtyMarker(0) === false, 'isDirtyMarker false on 0');

// 2. Stock 16 KiB postboot2 builder & synchronous classifyPb2 (on 128 KiB partition image)
const stock = Pb2Builder.makeStockPb216k();
_assert(stock.length === 16384, 'stock postboot2 must be 16384 bytes');
const pad128k = src => {{ const full = new Uint8Array(PB2_DATA.constants.PB2_SIZE); full.fill(0xFF); full.set(src, 0); return full; }};
const clsHybrid = Pb2Builder.classifyPb2(pad128k(pb2));
const clsStock = Pb2Builder.classifyPb2(pad128k(stock));
_assert(clsHybrid && clsHybrid.kind === 'v26_16k', 'classifyPb2 hybrid: ' + JSON.stringify(clsHybrid));
_assert(clsStock && clsStock.kind === 'stock', 'classifyPb2 stock: ' + JSON.stringify(clsStock));

// 3. RAM command buffer builder (Try Now apply + restore)
const patches = Pb2Builder.collectV24Patches(opts);
_assert(patches.all32.length > 0 && patches.all16.length > 0 && patches.copyBlob.length === PB2_DATA.pb2.layout.COPY_BLOB_LEN, 'collectV24Patches outputs valid patch lists');
const cmdApply = Pb2Builder.buildRamCommandBuffer(0, patches.all32, patches.all16, patches.copyBlob);
const cmdRestore = Pb2Builder.buildRamCommandBuffer(1, patches.all32, patches.all16, new Uint8Array(PB2_DATA.constants.RAM_SCRATCH_RESTORE_LEN));
_assert(cmdApply.length <= PB2_DATA.constants.RAM_CMD_TOTAL_LEN && cmdRestore.length === PB2_DATA.constants.RAM_CMD_TOTAL_LEN, 'RAM cmd buffers sized cleanly');

// 4. WebUSB framing checksum
const pkt = new Uint8Array([0x02, 0x10, 0x20, 0x30, 0x00, 0x03]);
_assert(WebUsbTransport.frameSum(pkt) === 0x60, 'frameSum matches sum of interior bytes');

// 5. DiagnosticReport PII/path redaction (macOS, Windows with spaces, Linux, 12-32 char hex IDs)
const redacted = DiagnosticReport.redactText(
  '/Users/alice/Desktop /home/carol/work C:\\\\Users\\\\Jane Doe\\\\docs SN=ABC123456 0123456789ABCDEF deadbeef01234567 0123456789abcdef0123456789abcdef'
);
_assert(!redacted.includes('alice'), 'macOS home path redacted');
_assert(!redacted.includes('carol'), 'Linux home path redacted');
_assert(!redacted.includes('Jane') && !redacted.includes('Doe'), 'Windows spaced home path redacted');
_assert(!redacted.includes('ABC123456'), 'serial redacted');
_assert(!redacted.includes('0123456789ABCDEF'), 'uppercase hex ID redacted');
_assert(!redacted.includes('deadbeef01234567'), 'lowercase 16-char hex ID redacted');
_assert(!redacted.includes('0123456789abcdef0123456789abcdef'), '32-char hex ID redacted');
const obj = DiagnosticReport.redactValue({{ user: 'bob', serialNumber: 'X99999', ok: 'safe' }});
_assert(obj.user === '[REDACTED]' && obj.serialNumber === '[REDACTED]' && obj.ok === 'safe', 'redactValue works');

// 6. DiagnosticScan module loaded cleanly & covers all 18 cave slots + OSD bitmask
_assert(typeof DiagnosticScan === 'object', 'DiagnosticScan exported');
_assert(PB2_DATA.plugin_hook_offsets.length === 18, 'expected all 18 plugin hook offsets');
for (const off of [0x030, 0x040, 0x1A8, 0x1B0, 0x1B8]) {{
  _assert(PB2_DATA.plugin_hook_offsets.includes(off), 'missing hook offset 0x' + off.toString(16));
}}
const scanSample = DiagnosticScan.scan({{
  camera: {{ model: 'DC-S5', sdSlot: 'B' }},
  measurements: {{
    signature: true, body: 'NTSC', ui: 'NTSC', armed: true, boot: 'hybrid', sd: 'RC_OK', bytes: 23236,
    cave: ['YC builder', '16-axis', 'OSD', 'OSD flip', 'LUT photo', 'LUT view'],
    loaded: ['synchro'], ticks: 10, state: {{ osd_hook_installed: 3 }}
  }}
}}, 'complete');
_assert(scanSample.blocks.hook_cave_map.active_slots.includes('OSD flip'), 'OSD flip cave decoded');
_assert(scanSample.blocks.hook_cave_map.active_slots.includes('LUT photo'), 'LUT photo cave decoded');
_assert(scanSample.features.find(f => f.key === 'plugin_runtime').detail.includes('OSD dirty+flip'), 'OSD bitmask decoded');
"""

    with tempfile.TemporaryDirectory(prefix="s5u-js-test-") as td:
        payload_file = Path(td) / "browser_payload.js"
        payload_file.write_text(browser_payload, encoding="utf-8")
        if kind == "node":
            # Execute in a clean browser-like VM context with NO `require` or `module` globals.
            runner = Path(td) / "run_node.cjs"
            runner.write_text(
                "const fs = require('node:fs'), vm = require('node:vm');\n"
                "const code = fs.readFileSync(process.argv[2], 'utf8');\n"
                "const ctx = vm.createContext({ console, setTimeout, clearTimeout, TextEncoder, TextDecoder, atob, btoa });\n"
                "vm.runInContext(code, ctx, { filename: 'browser_payload.js' });\n"
                "console.log('PASS web installer + diagnostics JS tests (node-vm)');\n",
                encoding="utf-8",
            )
            r = subprocess.run([*cmd, str(runner), str(payload_file)], capture_output=True, text=True, check=False)
        else:
            jsc_runner = Path(td) / "run_jsc.js"
            jsc_runner.write_text(
                browser_payload + "\nprint('PASS web installer + diagnostics JS tests (jsc)');\n",
                encoding="utf-8",
            )
            r = subprocess.run([*cmd, str(jsc_runner)], capture_output=True, text=True, check=False)
        if r.returncode != 0:
            raise SystemExit(f"JS tests failed ({kind}):\n{r.stdout}\n{r.stderr}")
        print(r.stdout.strip())


def main() -> int:
    test_html_and_copy_invariants()
    test_elf_parsers_and_asm_converter()
    test_web_installer_and_diagnostics_js()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
