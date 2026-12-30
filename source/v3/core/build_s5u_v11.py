#!/usr/bin/env python3
"""Build zero-reflash API v1.1 Stage-1 S5U.BIN (< 2 KiB) + Stage-2 S5UCORE.BIN (<= 23,488 B payload).

Offline only. Zero camera I/O, zero flash writes, zero Panasonic firmware bytes.
Supports macOS Xcode CLT (`macos`, byte-identical to 3.1.1), GNU Arm Embedded
(`gcc`), and LLVM (`llvm`).
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = pathlib.Path(__file__).resolve().parent
LOADER_DIR = HERE.parent / "loader"
PLUGINS_DIR = HERE.parent / "plugins"
SDK_DIR = HERE.parents[2] / "sdk"
BUILD_V11 = HERE.parents[1] / ".build" / "v3" / "v11"
sys.path.insert(0, str(LOADER_DIR))
sys.path.insert(0, str(SDK_DIR))

import pack_s5p
import pack_s5u as packer

_ELF_RT_C = pack_s5p._ELF_RT_C
detect_toolchain = pack_s5p.detect_toolchain

STAGE1_PART = 0x07EE7000
STAGE1_BASE = STAGE1_PART + 0x20
STAGE1_LIMIT = 0x07EE8000  # 4 KiB strict Stage-1 ceiling (well under v2.4's 8,160 B limit)

STAGE2_PART = 0x07EE8000   # 4 KiB aligned segment; 64 B S5U1 header sits at 0x07EE8000..0x07EE803F
STAGE2_BASE = STAGE2_PART + 0x40
STAGE2_ENTRY = STAGE2_BASE + 1
STAGE2_LIMIT = 0x07EEDC00  # 23,488 B payload ceiling below reserved 1 KiB CineLook bank (0x07EEDC00..0x07EEDFFF)

ARM_FLAGS = (
    "-target", "armv7-apple-ios10.0", "-march=armv7-r", "-mthumb", "-mfloat-abi=soft",
    "-mabi=aapcs", "-mstack-alignment=8", "-ffixed-r9", "-mno-unaligned-access",
    "-Wno-incompatible-sysroot",
)
C_FLAGS = ("-std=c11", "-Wall", "-Wextra", "-Werror", "-Wframe-larger-than=384", "-Os")
BARE_FLAGS = (
    "-ffreestanding", "-fno-builtin", "-mdynamic-no-pic", "-fno-stack-protector",
    "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-fno-jump-tables",
)

ELF_COMMON_FLAGS = (
    "-march=armv7-r", "-mthumb", "-mfloat-abi=soft", "-mabi=aapcs",
    "-ffixed-r9", "-mno-unaligned-access",
    "-ffreestanding", "-fno-builtin", "-fno-pic", "-fno-pie",
    "-fno-stack-protector", "-fno-unwind-tables",
    "-fno-asynchronous-unwind-tables", "-fno-jump-tables",
)
ELF_GCC_EXTRA = ("-fno-tree-loop-distribute-patterns",)
ELF_LLVM_EXTRA = ("--target=armv7r-none-eabi", "-mstack-alignment=8")


def macho_asm_to_elf(text: str, *, is_entry: bool = True) -> str:
    """Convert Mach-O Thumb-2 startup/trampoline assembly to ARM EABI ELF syntax."""
    sec = '.section .s5u.entry,"ax",%progbits' if is_entry else '.section .s5u.text,"ax",%progbits'
    out = [".syntax unified"]
    for line in text.splitlines():
        if line.startswith(".section __S5U,__text"):
            out.append(sec)
        elif line.startswith(".globl _"):
            sym = line[len(".globl _"):].strip()
            out.append(f".globl {sym}")
            out.append(".thumb_func")
        elif re.match(r"^_([A-Za-z0-9_]+):\s*$", line):
            out.append(line[1:])
        else:
            out.append(re.sub(r"\bbl\s+_([A-Za-z0-9_]+)\b", r"bl \1", line))
    return "\n".join(out) + "\n"


def _elf_core_linker_script(base_addr: int, entry_sym: str) -> str:
    return (
        f"ENTRY({entry_sym})\n"
        "SECTIONS {\n"
        f"  . = 0x{base_addr:08X};\n"
        "  .s5u : {\n"
        "    KEEP(*(.s5u.entry))\n"
        "    *(.s5u.text .s5u.text.* .text .text.*)\n"
        "    . = ALIGN(4);\n"
        "    *(.s5u.rodata .s5u.rodata.* .rodata .rodata.*)\n"
        "  }\n"
        "  /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .ARM.attributes .comment .note*) }\n"
        "}\n"
    )


def _finalize_flat_sections(
    sections: list[tuple[int, bytes]], base_addr: int, limit_addr: int, skip_prefix: int
) -> bytes:
    if not sections:
        raise ValueError("no code/const sections found")
    sections.sort(key=lambda x: x[0])
    if sections[0][0] != base_addr:
        raise ValueError(f"first section must start at 0x{base_addr:08X}, got 0x{sections[0][0]:08X}")
    image = bytearray()
    end = base_addr
    for addr, data in sections:
        if addr < end:
            raise ValueError("overlapping sections")
        if addr + len(data) > limit_addr:
            raise ValueError(
                f"section @ 0x{addr:08X}+{len(data)} exceeds limit 0x{limit_addr:08X}"
            )
        image.extend(bytes(addr - end))
        image.extend(data)
        end = addr + len(data)
    if skip_prefix:
        if image[:skip_prefix] != bytes(skip_prefix):
            raise ValueError(f"first 0x{skip_prefix:X} bytes must be zero")
        payload = bytearray(image[skip_prefix:])
    else:
        payload = image
    if len(payload) % 2:
        payload.append(0)
    return bytes(payload)


def extract_sections(blob: bytes, base_addr: int, limit_addr: int, skip_prefix: int = 0) -> bytes:
    magic, cpu, _, filetype, ncmds, _, flags = struct.unpack_from("<7I", blob)
    if (magic, cpu, filetype) != (0xFEEDFACE, 12, 2) or (flags & 0x200000):
        raise ValueError("expected static non-PIE ARM32 Mach-O")
    sections = {}
    cur = 28
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", blob, cur)
        if cmd == 0x01:
            nsects = struct.unpack_from("<I", blob, cur + 48)[0]
            soff = cur + 56
            for _ in range(nsects):
                name, seg, addr, size, off, _, _, relocs, kind, _, _ = struct.unpack_from(
                    "<16s16s9I", blob, soff
                )
                soff += 68
                if size == 0:
                    continue
                name = name.rstrip(b"\0")
                seg = seg.rstrip(b"\0")
                if seg != b"__S5U" or name not in (b"__text", b"__const"):
                    raise ValueError(f"unexpected section {seg!r}/{name!r}")
                if relocs or addr < base_addr or addr + size > limit_addr:
                    raise ValueError(
                        f"invalid section {name!r} @ 0x{addr:08X}+{size} (bounds 0x{base_addr:08X}..0x{limit_addr:08X})"
                    )
                sections[name] = (addr, blob[off : off + size])
        cur += cmdsize

    if b"__text" not in sections or sections[b"__text"][0] != base_addr:
        raise ValueError(f"__text must start at 0x{base_addr:08X}")
    return _finalize_flat_sections(list(sections.values()), base_addr, limit_addr, skip_prefix)


def extract_elf_sections(blob: bytes, base_addr: int, limit_addr: int, skip_prefix: int = 0) -> bytes:
    if len(blob) < 52 or blob[:4] != b"\x7fELF":
        raise ValueError("expected static little-endian ARM32 ELF")
    ident, e_type, e_machine, _, e_entry, _, e_shoff, _, _, _, _, e_shentsize, e_shnum, _ = (
        struct.unpack_from("<16sHHIIIIIHHHHHH", blob, 0)
    )
    if ident[4] != 1 or ident[5] != 1 or e_type != 2 or e_machine != 40:
        raise ValueError("expected static little-endian ARM32 ELF executable")
    if e_shentsize != 40 or e_shoff == 0 or e_shoff + e_shnum * 40 > len(blob):
        raise ValueError("invalid ELF section header table")
    if (e_entry & 1) == 0:
        raise ValueError(f"ELF entry 0x{e_entry:08X} must be a Thumb address (odd)")
    entry_addr = e_entry & ~1
    if entry_addr != base_addr + skip_prefix:
        raise ValueError(f"ELF entry 0x{entry_addr:08X} must match payload start 0x{base_addr + skip_prefix:08X}")

    sections: list[tuple[int, bytes]] = []
    entry_in_exec = False
    for i in range(e_shnum):
        _, sh_type, sh_flags, sh_addr, sh_off, sh_size, _, _, _, _ = struct.unpack_from(
            "<10I", blob, e_shoff + i * 40
        )
        if (sh_flags & 0x2) == 0 or sh_size == 0:
            continue
        if sh_type != 1:  # Only SHT_PROGBITS allowed (no .bss in Stage 1 / Stage 2)
            raise ValueError(f"unexpected allocatable ELF section type {sh_type} @ 0x{sh_addr:08X}")
        if sh_addr < base_addr or sh_addr + sh_size > limit_addr:
            raise ValueError(
                f"invalid ELF section @ 0x{sh_addr:08X}+{sh_size} (bounds 0x{base_addr:08X}..0x{limit_addr:08X})"
            )
        if sh_off + sh_size > len(blob):
            raise ValueError(f"ELF section @ 0x{sh_addr:08X} extends past EOF ({sh_off + sh_size} > {len(blob)})")
        if (sh_flags & 0x4) and sh_addr <= entry_addr < sh_addr + sh_size:
            entry_in_exec = True
        sections.append((sh_addr, blob[sh_off : sh_off + sh_size]))

    if not entry_in_exec:
        raise ValueError(f"ELF entry 0x{entry_addr:08X} does not lie inside an executable section")
    return _finalize_flat_sections(sections, base_addr, limit_addr, skip_prefix)


def pack_s5u_custom(payload: bytes, entry_addr: int) -> bytes:
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    sha = hashlib.sha256(payload).digest()
    hdr = struct.pack(
        "<IHHIIII32s8s",
        packer.S5U_MAGIC,
        packer.S5U_ABI_VERSION,
        packer.S5U_TARGET_MC801_FW29,
        len(payload),
        entry_addr,
        packer.S5U_FLAG_SHA256,
        crc,
        sha,
        b"\x00" * 8,
    )
    return hdr + payload


def _elf_cc_ld(tc: str) -> tuple[list[str], str]:
    if tc == "gcc":
        return ["arm-none-eabi-gcc", *ELF_GCC_EXTRA], "arm-none-eabi-ld"
    if tc == "llvm":
        return ["clang", *ELF_LLVM_EXTRA], "ld.lld"
    raise ValueError(f"unsupported ELF toolchain {tc!r}")


def _build_elf_rt(work: pathlib.Path, cc: list[str]) -> pathlib.Path:
    rt_c = work / "elf_rt.c"
    rt_o = work / "elf_rt.o"
    if not rt_o.exists():
        rt_c.write_text(_ELF_RT_C, encoding="ascii")
        subprocess.run(
            [*cc, *ELF_COMMON_FLAGS, *C_FLAGS, "-ffunction-sections", "-c", str(rt_c), "-o", str(rt_o)],
            check=True,
        )
    return rt_o


def build_stage1(work: pathlib.Path, tc: str = "macos") -> bytes:
    stage_o = work / "stage1_stub.o"
    s1_o = work / "s5u_stage1.o"
    if tc == "macos":
        macho = work / "stage1.macho"
        subprocess.run(["xcrun", "clang", *ARM_FLAGS, "-c", str(HERE / "stage.s"), "-o", str(stage_o)], check=True)
        subprocess.run(
            [
                "xcrun", "clang", *ARM_FLAGS, *C_FLAGS, *BARE_FLAGS,
                "-DS5U_CAMERA", f"-I{HERE}", f"-I{SDK_DIR}", "-fstack-usage",
                "-c", str(HERE / "s5u_stage1.c"), "-o", str(s1_o),
            ],
            check=True,
        )
        subprocess.run(
            [
                "xcrun", "ld", "-arch", "armv7", "-static", "-no_pie", "-no_uuid",
                "-pagezero_size", "0", "-segaddr", "__S5U", hex(STAGE1_PART),
                "-rename_section", "__TEXT", "__cstring", "__S5U", "__const",
                "-rename_section", "__DATA", "__const", "__S5U", "__const",
                "-e", "_s5u_stage", "-o", str(macho), str(stage_o), str(s1_o),
            ],
            check=True,
        )
        payload = extract_sections(macho.read_bytes(), STAGE1_PART, STAGE1_LIMIT, skip_prefix=0x20)
        return packer.pack_s5u(payload)

    cc, ld = _elf_cc_ld(tc)
    elf_s = work / "stage1_elf.s"
    elf_s.write_text(macho_asm_to_elf((HERE / "stage.s").read_text(encoding="ascii")), encoding="ascii")
    lds = work / "stage1.ld"
    lds.write_text(_elf_core_linker_script(STAGE1_PART, "s5u_stage"), encoding="ascii")
    elf = work / "stage1.elf"
    subprocess.run([*cc, *ELF_COMMON_FLAGS, "-c", str(elf_s), "-o", str(stage_o)], check=True)
    subprocess.run(
        [
            *cc, *ELF_COMMON_FLAGS, *C_FLAGS,
            "-DS5U_CAMERA", f"-I{HERE}", f"-I{SDK_DIR}", "-fstack-usage",
            "-c", str(HERE / "s5u_stage1.c"), "-o", str(s1_o),
        ],
        check=True,
    )
    rt_o = _build_elf_rt(work, cc)
    subprocess.run([ld, "-T", str(lds), "-nostdlib", "--gc-sections", "-o", str(elf), str(stage_o), str(s1_o), str(rt_o)], check=True)
    payload = extract_elf_sections(elf.read_bytes(), STAGE1_PART, STAGE1_LIMIT, skip_prefix=0x20)
    return packer.pack_s5u(payload)


def build_stage2(work: pathlib.Path, tc: str = "macos") -> bytes:
    stage2_o = work / "stage2_stub.o"
    entry_o = work / "s5u_entry_v11.o"
    host_o = work / "s5p_host_v11.o"
    if tc == "macos":
        macho = work / "stage2.macho"
        subprocess.run(["xcrun", "clang", *ARM_FLAGS, "-c", str(HERE / "stage2.s"), "-o", str(stage2_o)], check=True)
        objs = [str(stage2_o)]
        for src, dst in ((HERE / "s5u_entry.c", entry_o), (PLUGINS_DIR / "s5p_host.c", host_o)):
            subprocess.run(
                [
                    "xcrun", "clang", *ARM_FLAGS, *C_FLAGS, *BARE_FLAGS,
                    "-DS5U_CAMERA", "-DS5U_STAGE2",
                    f"-I{HERE}", f"-I{PLUGINS_DIR}", f"-I{SDK_DIR}", "-fstack-usage",
                    "-c", str(src), "-o", str(dst),
                ],
                check=True,
            )
        objs.extend([str(entry_o), str(host_o)])
        subprocess.run(
            [
                "xcrun", "ld", "-arch", "armv7", "-static", "-no_pie", "-no_uuid",
                "-pagezero_size", "0", "-segaddr", "__S5U", hex(STAGE2_PART),
                "-rename_section", "__TEXT", "__cstring", "__S5U", "__const",
                "-rename_section", "__DATA", "__const", "__S5U", "__const",
                "-e", "_s5u_stage2", "-o", str(macho), *objs,
            ],
            check=True,
        )
        payload = extract_sections(macho.read_bytes(), STAGE2_PART, STAGE2_LIMIT, skip_prefix=0x40)
        return pack_s5u_custom(payload, STAGE2_ENTRY)

    cc, ld = _elf_cc_ld(tc)
    elf_s = work / "stage2_elf.s"
    elf_s.write_text(macho_asm_to_elf((HERE / "stage2.s").read_text(encoding="ascii"), is_entry=True), encoding="ascii")
    lds = work / "stage2.ld"
    lds.write_text(_elf_core_linker_script(STAGE2_PART, "s5u_stage2"), encoding="ascii")
    elf = work / "stage2.elf"
    subprocess.run([*cc, *ELF_COMMON_FLAGS, "-c", str(elf_s), "-o", str(stage2_o)], check=True)
    objs = [str(stage2_o)]
    for src, dst in ((HERE / "s5u_entry.c", entry_o), (PLUGINS_DIR / "s5p_host.c", host_o)):
        subprocess.run(
            [
                *cc, *ELF_COMMON_FLAGS, *C_FLAGS,
                "-DS5U_CAMERA", "-DS5U_STAGE2",
                f"-I{HERE}", f"-I{PLUGINS_DIR}", f"-I{SDK_DIR}", "-fstack-usage",
                "-c", str(src), "-o", str(dst),
            ],
            check=True,
        )
    rt_o = _build_elf_rt(work, cc)
    objs.extend([str(entry_o), str(host_o), str(rt_o)])
    subprocess.run(
        [ld, "-T", str(lds), "-nostdlib", "--gc-sections", "-o", str(elf), *objs],
        check=True,
    )
    payload = extract_elf_sections(elf.read_bytes(), STAGE2_PART, STAGE2_LIMIT, skip_prefix=0x40)
    return pack_s5u_custom(payload, STAGE2_ENTRY)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Stage-1 S5U.BIN and Stage-2 S5UCORE.BIN")
    ap.add_argument("--toolchain", choices=("auto", "macos", "gcc", "llvm"), default="auto")
    args = ap.parse_args()
    tc = detect_toolchain(args.toolchain)

    out_dir = BUILD_V11
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        work = pathlib.Path(td)
        s1_bin = build_stage1(work, tc=tc)
        s2_bin = build_stage2(work, tc=tc)

    s1_out = out_dir / "S5U.BIN"
    s2_out = out_dir / "S5UCORE.BIN"
    s1_out.write_bytes(s1_bin)
    s2_out.write_bytes(s2_bin)

    s1_info = packer.verify_s5u(s1_bin)
    s2_plen = len(s2_bin) - 64
    s2_crc = struct.unpack_from("<I", s2_bin, 0x14)[0]
    print(
        f"Stage-1 S5U.BIN ({tc}): {len(s1_bin):5d} B (payload {s1_info['payload_len']}/{STAGE1_LIMIT - STAGE1_BASE} B, "
        f"entry=0x{s1_info['entry']:08X}, crc32=0x{s1_info['crc32']:08X})"
    )
    print(
        f"Stage-2 S5UCORE.BIN ({tc}): {len(s2_bin):5d} B (payload {s2_plen}/{STAGE2_LIMIT - STAGE2_BASE} B, "
        f"entry=0x{STAGE2_ENTRY:08X}, crc32=0x{s2_crc:08X})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
