#!/usr/bin/env python3
"""
File: sw/build_bench.py
Builds Gate 2B bare-metal RV32I firmware, checks memory/ISA constraints, and exports hex/golden.
"""

import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SW_SRC = REPO_ROOT / "sw" / "src"
OUT_DIR = REPO_ROOT / "sim_build" / "phase3"
IMEM_WORDS = 4096
DMEM_WORDS = 1024
IMEM_LIMIT_BYTES = IMEM_WORDS * 4
DMEM_LIMIT_BYTES = DMEM_WORDS * 4
DMEM_DATA_BSS_LIMIT = 3584  # Leave >= 512 B for stack + mailbox inside 4 KB DMEM.

COMMON_FLAGS = [
    "-O2",
    "-march=rv32i",
    "-mabi=ilp32",
    "-ffreestanding",
    "-nostdlib",
    "-fno-builtin",
    "-Wall",
    "-Wextra",
    "--param=min-pagesize=0",
]


def find_tool(candidates: List[str]) -> str:
    for c in candidates:
        p = shutil.which(c)
        if p:
            return p
        path_obj = Path(c)
        if path_obj.is_file():
            return str(path_obj)
    raise FileNotFoundError(f"None of these tools were found: {candidates}")


def run_cmd(cmd: List[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"+ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed with exit code {proc.returncode}: {' '.join(cmd)}")
    return proc


def parse_section_vmas(objdump_bin: str, elf_path: Path) -> Dict[str, Tuple[int, int]]:
    proc = run_cmd([objdump_bin, "-h", str(elf_path)])
    sections: Dict[str, Tuple[int, int]] = {}
    pat = re.compile(r"^\s*\d+\s+(\.\S+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)")
    for line in proc.stdout.splitlines():
        m = pat.match(line)
        if m:
            name = m.group(1)
            size = int(m.group(2), 16)
            vma = int(m.group(3), 16)
            if size > 0:
                sections[name] = (vma, size)
    return sections


def dump_section_to_mem(
    objcopy_bin: str,
    elf_path: Path,
    sec_name: str,
    vma: int,
    mem: List[int],
    addr_mask: int,
    tmp_bin: Path,
) -> int:
    run_cmd([objcopy_bin, "-O", "binary", "-j", sec_name, str(elf_path), str(tmp_bin)])
    raw = tmp_bin.read_bytes()
    if len(raw) % 4 != 0:
        raw += b"\x00" * (4 - (len(raw) % 4))
    n_words = len(raw) // 4
    base_word = (vma & addr_mask) >> 2
    for i in range(n_words):
        if base_word + i >= len(mem):
            raise RuntimeError(f"Section {sec_name} exceeds memory at word {base_word + i}")
        mem[base_word + i] = struct.unpack_from("<I", raw, i * 4)[0]
    return n_words


def compute_golden_via_cryptography() -> Tuple[bytes, bytes]:
    py_code = (
        "from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes\n"
        "key = bytes.fromhex('000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f')\n"
        "pt0 = bytes.fromhex('00112233445566778899aabbccddeeff')\n"
        "def enc(p):\n"
        "    e = Cipher(algorithms.AES(key), modes.ECB()).encryptor()\n"
        "    return e.update(p) + e.finalize()\n"
        "ct0 = enc(pt0)\n"
        "w0 = [(int.from_bytes(pt0[j:j+4], 'big') + 15*0x01010101) & 0xffffffff for j in range(0,16,4)]\n"
        "pt15 = b''.join(x.to_bytes(4, 'big') for x in w0)\n"
        "ct15 = enc(pt15)\n"
        "print(ct0.hex(), ct15.hex())\n"
    )
    try:
        import cryptography  # noqa: F401
        proc = subprocess.run([sys.executable, "-c", py_code], capture_output=True, text=True, check=True)
    except ImportError:
        proc = subprocess.run(
            ["wsl", "-d", "Ubuntu", "--", "python3", "-c", py_code],
            capture_output=True,
            text=True,
            check=True,
        )
    parts = proc.stdout.strip().split()
    return bytes.fromhex(parts[0]), bytes.fromhex(parts[1])


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    amd_bin = Path(r"C:\AMDDesignTools\2026.1\gnu\riscv\nt\bin")
    gcc = find_tool(["riscv32-unknown-elf-gcc", "riscv64-unknown-elf-gcc", str(amd_bin / "riscv64-unknown-elf-gcc.exe")])
    objcopy = find_tool(["riscv32-unknown-elf-objcopy", "riscv64-unknown-elf-objcopy", str(amd_bin / "riscv64-unknown-elf-objcopy.exe")])
    objdump = find_tool(["riscv32-unknown-elf-objdump", "riscv64-unknown-elf-objdump", str(amd_bin / "riscv64-unknown-elf-objdump.exe")])
    size_bin = find_tool(["riscv32-unknown-elf-size", "riscv64-unknown-elf-size", str(amd_bin / "riscv64-unknown-elf-size.exe")])

    print("=== COMPILER VERSION ===")
    run_cmd([gcc, "--version"])

    print("\n=== COMPILE & LINK (COMMON FLAGS FOR HW AND SW) ===")
    objs: List[Path] = []
    sources = ["crt0.S", "aes256_hw.c", "aes256_sw.c", "aes256_bench.c"]
    for src_name in sources:
        src_path = SW_SRC / src_name
        obj_path = OUT_DIR / (src_name.replace(".", "_") + ".o")
        run_cmd([gcc] + COMMON_FLAGS + ["-c", str(src_path), "-o", str(obj_path)])
        objs.append(obj_path)

    elf_path = OUT_DIR / "aes256_bench.elf"
    link_ld = SW_SRC / "link.ld"
    run_cmd([gcc] + COMMON_FLAGS + ["-T", str(link_ld), "-Wl,--build-id=none", "-Wl,--gc-sections", "-o", str(elf_path)] + [str(o) for o in objs])

    print("\n=== SIZE CHECK (IMEM <= 16 KB, DMEM <= 4 KB) ===")
    size_proc = run_cmd([size_bin, str(elf_path)])
    size_lines = [ln.strip() for ln in size_proc.stdout.splitlines() if ln.strip()]
    if len(size_lines) < 2:
        raise RuntimeError("Unexpected output from size tool")
    cols = size_lines[1].split()
    text_b, data_b, bss_b = int(cols[0]), int(cols[1]), int(cols[2])
    # Berkeley 'text' folds .rodata in, but link.ld places .rodata in DMEM: budgets are checked per section below.
    print(f"PARSED_SIZE text={text_b} data={data_b} bss={bss_b} data+bss={data_b + bss_b}")

    print("\n=== OBJDUMP ISA AUDIT (NO SUB-WORD LD/ST, NO RV32M) ===")
    dis_proc = run_cmd([objdump, "-d", str(elf_path)], check=True)
    dis_path = OUT_DIR / "aes256_bench.dis"
    dis_path.write_text(dis_proc.stdout, encoding="utf-8")

    # Audit instruction mnemonics only (column 3 of objdump -d lines like "  1000c:  00000013  nop")
    instr_pat = re.compile(r"^\s*[0-9a-fA-F]+:\s+[0-9a-fA-F]+\s+([a-z][a-z0-9.]*)")
    subword_hits: List[str] = []
    rv32m_hits: List[str] = []
    subword_ops = {"lb", "lbu", "lh", "lhu", "sb", "sh"}
    for line in dis_proc.stdout.splitlines():
        m = instr_pat.match(line)
        if not m:
            continue
        op = m.group(1)
        if op in subword_ops:
            subword_hits.append(line.strip())
        if re.match(r"^(mul|div|rem)", op):
            rv32m_hits.append(line.strip())

    print(f"ISA_AUDIT subword_ldst_count={len(subword_hits)} rv32m_count={len(rv32m_hits)}")
    if subword_hits:
        for h in subword_hits[:10]:
            print(f"  SUBWORD: {h}", file=sys.stderr)
        raise RuntimeError(f"Forbidden sub-word load/store instructions emitted ({len(subword_hits)})")
    if rv32m_hits:
        for h in rv32m_hits[:10]:
            print(f"  RV32M: {h}", file=sys.stderr)
        raise RuntimeError(f"Forbidden RV32M instructions emitted ({len(rv32m_hits)})")

    print("\n=== EXTRACT WORD-ADDRESSED HEX FILES ===")
    sections = parse_section_vmas(objdump, elf_path)
    print(f"SECTIONS: {sections}")

    imem_sections = (".text.boot", ".text")
    dmem_sections = (".rodata", ".data", ".bss")
    imem_used = sum(sections[s][1] for s in imem_sections if s in sections)
    dmem_end = max(((sections[s][0] & 0x0FFF) + sections[s][1] for s in dmem_sections if s in sections), default=0)
    print(f"MEM_BUDGET imem_used={imem_used}/{IMEM_LIMIT_BYTES} "
          f"dmem_static_end={dmem_end}/{DMEM_DATA_BSS_LIMIT} (DMEM {DMEM_LIMIT_BYTES} B incl. stack/mailbox)")
    if imem_used > IMEM_LIMIT_BYTES:
        raise RuntimeError(f"IMEM overflow: .text.boot+.text={imem_used} > {IMEM_LIMIT_BYTES}")
    if dmem_end > DMEM_DATA_BSS_LIMIT:
        raise RuntimeError(f"DMEM budget exceeded: static end (.rodata/.data/.bss)={dmem_end} > {DMEM_DATA_BSS_LIMIT}")

    imem = [0x00000013] * IMEM_WORDS  # NOP fill
    dmem = [0x00000000] * DMEM_WORDS
    tmp_bin = OUT_DIR / "sec_tmp.bin"

    for sec in (".text.boot", ".text"):
        if sec in sections:
            vma, _ = sections[sec]
            n = dump_section_to_mem(objcopy, elf_path, sec, vma, imem, 0x3FFF, tmp_bin)
            print(f"  IMEM {sec:<12} vma=0x{vma:08x} words={n} (word_idx={(vma & 0x3FFF) >> 2})")

    for sec in (".rodata", ".data"):
        if sec in sections:
            vma, _ = sections[sec]
            n = dump_section_to_mem(objcopy, elf_path, sec, vma, dmem, 0x0FFF, tmp_bin)
            print(f"  DMEM {sec:<12} vma=0x{vma:08x} words={n} (word_idx={(vma & 0x0FFF) >> 2})")

    if tmp_bin.exists():
        tmp_bin.unlink()

    imem_hex = OUT_DIR / "bench_imem.hex"
    dmem_hex = OUT_DIR / "bench_dmem.hex"
    imem_hex.write_text("\n".join(f"{w:08x}" for w in imem) + "\n", encoding="utf-8")
    dmem_hex.write_text("\n".join(f"{w:08x}" for w in dmem) + "\n", encoding="utf-8")

    cold_ct, warm15_ct = compute_golden_via_cryptography()
    assert cold_ct.hex() == "8ea2b7ca516745bfeafc49904b496089", "FIPS 197 C.3 golden mismatch!"
    golden_path = OUT_DIR / "bench_golden.txt"
    golden_path.write_text(f"{cold_ct.hex()} {warm15_ct.hex()}\n", encoding="utf-8")
    print(f"GOLDEN cold_c3={cold_ct.hex()} warm15={warm15_ct.hex()} -> {golden_path}")
    print("BUILD_BENCH_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
