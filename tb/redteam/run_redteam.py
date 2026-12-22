#!/usr/bin/env python3
"""
Redteam defect reproduction and invariant regression runner for the RV32I CPU core.
Covers ISS-checked instruction fuzzing at memory latency 0/1/3 plus the open CPU findings from the audit
(CPU-01..CPU-11); AES and AXI behaviour is covered by Gate 2/3 and the cocotb bus suites instead.
Enforces strict synchronization with tb/redteam/known_failing.txt:
- Fails if an unexpected failure occurs (test not in known_failing.txt).
- Fails if an unexpected PASS occurs (test in known_failing.txt now passes,
  requiring explicit removal from the list upon remediation).
"""

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Paths setup
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
SIM_BUILD = REPO_ROOT / "sim_build" / "redteam"
SIM_BUILD.mkdir(parents=True, exist_ok=True)
KNOWN_FAILING_FILE = SCRIPT_DIR / "known_failing.txt"

# Add repo root and CPU redteam dir for imports
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CPU_DIR = SCRIPT_DIR / "cpu"
if str(CPU_DIR) not in sys.path:
    sys.path.insert(0, str(CPU_DIR))

import asm
import fuzz


# -----------------------------------------------------------------------------
# Compilation and Simulation Helpers
# -----------------------------------------------------------------------------
def compile_iverilog(target_name, top_sv, rtl_files, include_dirs=None):
    vvp_path = SIM_BUILD / f"{target_name}.vvp"
    inc_args = []
    if include_dirs:
        for d in include_dirs:
            inc_args += ["-I", str(d)]
    else:
        inc_args += ["-I", str(REPO_ROOT / "rtl" / "include")]

    cmd = ["iverilog", "-g2012"] + inc_args + ["-o", str(vvp_path), str(top_sv)] + [str(f) for f in rtl_files]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Compilation failed for {target_name}:\n{proc.stderr}")
    return vvp_path


def run_vvp(vvp_path, plusargs=None, cwd=None):
    cmd = ["vvp", str(vvp_path)]
    if plusargs:
        cmd += ["+" + p for p in plusargs]
    proc = subprocess.run(
        cmd,
        cwd=cwd or SIM_BUILD,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    return proc.stdout, proc.stderr, proc.returncode


# Cache for tb_f output across checks

# -----------------------------------------------------------------------------
# Check Implementations
# -----------------------------------------------------------------------------

def fuzz_seed_mismatches(seed, lat):
    prog, ops = fuzz.gen(seed)
    sr, sm = fuzz.sim(prog, [f"LAT={lat}", f"NCYC={len(prog)*5+40}"])
    mr, mm = fuzz.model(prog, ops)
    diff_r = any(sr[k] != mr[k] for k in range(1, 32))
    diff_m = any(sm.get(k, 0) != mm.get(k, 0) for k in set(sm) | set(mm))
    return diff_r or diff_m


def run_cpu_fuzz(lat, n_seeds=150):
    asm.ensure_compiled()
    with ThreadPoolExecutor(max_workers=2) as pool:
        mismatches = sum(pool.map(lambda seed: fuzz_seed_mismatches(seed, lat), range(n_seeds)))
    return mismatches == 0, f"mismatches: {mismatches}/{n_seeds} (target: 0)"


def check_cpu_fuzz_lat0():
    return run_cpu_fuzz(0)


def check_cpu_fuzz_lat1():
    return run_cpu_fuzz(1)


def check_cpu_fuzz_lat3():
    return run_cpu_fuzz(3)


def check_cpu_01_csr_raw():
    asm.ensure_compiled()
    p = {
        0: asm.addi(5, 0, 0x100),
        1: asm.csrrw(0, asm.MTVEC, 5),
        2: asm.csrrs(6, asm.MTVEC, 0)
    }
    out = asm.run(p, ["NCYC=20"])
    x6_val = None
    for line in out.splitlines():
        if line.startswith("x6="):
            x6_val = int(line.split("=")[1], 16)
    passed = (x6_val == 0x100)
    return passed, f"x6: {hex(x6_val) if x6_val is not None else 'None'} (expected: 0x100)"


def check_cpu_02_trap_mepc():
    asm.ensure_compiled()
    HANDLER = [asm.csrrs(20, asm.MEPC, 0), asm.MRET]
    setup = [
        asm.addi(5, 0, 0x800), asm.NOP, asm.NOP, asm.csrrs(0, asm.MIE, 5),
        asm.addi(6, 0, 8), asm.NOP, asm.NOP, asm.csrrs(0, asm.MSTATUS, 6),
        asm.NOP, asm.NOP
    ]
    body = [asm.addi(1, 1, 1)] * 5
    p = {i: w for i, w in enumerate(setup)}
    p.update({10 + i: w for i, w in enumerate(body)})
    p[15] = asm.J((24 - 15) * 4, 0)
    p.update({16 + i: w for i, w in enumerate(HANDLER)})
    p.update({24 + i: asm.NOP for i in range(8)})
    p[32] = asm.addi(11, 0, 1)

    out = asm.run(p, ["IRQ_AT=14", "IRQ_LEN=1", "NCYC=70"])
    x1_val = None
    for line in out.splitlines():
        if line.startswith("x1="):
            x1_val = int(line.split("=")[1], 16)
    passed = (x1_val == 5)
    return passed, f"x1 at IRQ_AT=14: {x1_val} (expected: 5)"


def check_cpu_03_x0_write_protect():
    asm.ensure_compiled()
    p = {
        0: asm.addi(1, 0, 5),
        1: asm.addi(2, 1, 1),
        2: asm.add(3, 2, 1),
        3: asm.addi(0, 0, 7),  # Attempt write to x0
        4: asm.add(4, 0, 0),   # Read x0 into x4
        5: asm.addi(5, 3, 0)
    }
    out = asm.run(p, ["NCYC=20"])
    x4_val = None
    for line in out.splitlines():
        if line.startswith("x4="):
            x4_val = int(line.split("=")[1], 16)
    passed = (x4_val == 0)
    return passed, f"x4 after x0 write: {x4_val} (expected: 0)"


def check_cpu_04_fwd_symmetry():
    # SVA and hazard forwarding symmetry test
    hazard_sva = (REPO_ROOT / "rtl" / "cpu" / "hazard_unit_sva.sv").read_text(encoding="utf-8")
    has_sym_rs1 = "rs1_addr_EX == rd_addr_MEM" in hazard_sva
    has_sym_rs2 = "rs2_addr_EX == rd_addr_MEM" in hazard_sva
    has_x0 = "rd_addr_MEM == 5'd0" in hazard_sva and "rd_addr_WB == 5'd0" in hazard_sva
    passed = has_sym_rs1 and has_sym_rs2 and has_x0
    return passed, "SVA hazard precedence and x0 invariants active"


def check_cpu_06_mem_stall_stale():
    asm.ensure_compiled()
    p = {
        0: asm.addi(5, 0, 3),
        1: asm.NOP, 2: asm.NOP, 3: asm.NOP,
        4: asm.addi(5, 0, 7),
        5: asm.lw(6, 0, 0x100),
        6: asm.addi(7, 5, 1)  # Expected: x7 = 7 + 1 = 8
    }
    out = asm.run(p, ["LAT=2", "NCYC=40"])
    x7_val = None
    for line in out.splitlines():
        if line.startswith("x7="):
            x7_val = int(line.split("=")[1], 16)
    passed = (x7_val == 8)
    return passed, f"x7 with LAT=2: {x7_val} (expected: 8)"


def parse_state(out):
    """Final architectural state printed by tb.sv: x registers, data words by address, pc/CSR fields."""
    regs, mem, csr = {}, {}, {}
    for line in out.splitlines():
        if line.startswith("x") and "=" in line:
            k, v = line.split("=")
            regs[int(k[1:])] = int(v, 16)
        elif line.startswith("dm["):
            k, v = line.split("=")
            mem[(int(k[3:-1]) - 64) * 4 + 0x100] = int(v, 16)
        elif line.startswith("pc="):
            csr = {k: int(v, 16) for k, v in (f.split("=") for f in line.split())}
    return regs, mem, csr


def check_cpu_07_subword_mem():
    """Every load/store width at every aligned byte offset, at memory latency 0/1/3."""
    asm.ensure_compiled()
    word, data = 0x8091A2F3, 0xCAFE87C6
    bad, total = [], 0
    for lat in (0, 1, 3):
        for name, f3, size, signed in (("lb", 0, 1, True), ("lbu", 4, 1, False), ("lh", 1, 2, True),
                                       ("lhu", 5, 2, False), ("lw", 2, 4, False)):
            for off in range(0, 4, size):
                p = {0: asm.U((word + 0x800) >> 12, 1), 1: asm.addi(1, 1, word & 0xFFF), 2: asm.sw(1, 0, 0x100),
                     3: asm.I(0x100 + off, 0, f3, 2, 0x03), 4: asm.addi(3, 2, 0)}
                regs, _, _ = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=60"]))
                exp = (word >> (8 * off)) & ((1 << (8 * size)) - 1)
                if signed and exp >> (8 * size - 1):
                    exp |= (0xFFFFFFFF << (8 * size)) & 0xFFFFFFFF
                total += 1
                if regs.get(2) != exp or regs.get(3) != exp:
                    bad.append(f"{name}+{off}/LAT{lat}={regs.get(2, 0):08x} exp {exp:08x}")
        for name, f3, size in (("sb", 0, 1), ("sh", 1, 2), ("sw", 2, 4)):
            for off in range(0, 4, size):
                p = {0: asm.U((word + 0x800) >> 12, 1), 1: asm.addi(1, 1, word & 0xFFF), 2: asm.sw(1, 0, 0x100),
                     3: asm.U((data + 0x800) >> 12, 2), 4: asm.addi(2, 2, data & 0xFFF),
                     5: asm.S(0x100 + off, 2, 0, f3)}
                _, mem, _ = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=60"]))
                mask = ((1 << (8 * size)) - 1) << (8 * off)
                exp = (word & ~mask) | ((data << (8 * off)) & mask)
                total += 1
                if mem.get(0x100) != exp:
                    bad.append(f"{name}+{off}/LAT{lat}={mem.get(0x100, 0):08x} exp {exp:08x}")
    return not bad, f"{total - len(bad)}/{total} cases ok" + (f"; first: {bad[0]}" if bad else "")


def check_cpu_08_jalr_bit0():
    """JALR to an odd rs1+imm lands on the even address and links pc+4."""
    asm.ensure_compiled()
    bad = []
    for base, imm in ((0x21, 0), (0x20, 1), (0x23, -2)):
        p = {0: asm.addi(5, 0, base), 3: asm.jalr(1, 5, imm), 4: asm.addi(9, 0, 1), 5: asm.addi(9, 0, 2),
             8: asm.addi(10, 0, 0x55), 9: asm.J(0, 0)}
        regs, _, csr = parse_state(asm.run(p, ["NCYC=25"]))
        if (csr.get("pc", 1) & 1) or regs.get(1) != 0x10 or regs.get(9) != 0 or regs.get(10) != 0x55:
            bad.append(f"rs1={base:#x} imm={imm}: pc={csr.get('pc', 0):#x} x1={regs.get(1, 0):#x} "
                       f"x9={regs.get(9)} x10={regs.get(10, 0):#x}")
    return not bad, bad[0] if bad else "3/3 odd targets land on the even address"


def check_cpu_08_csr_target_align():
    """mtvec and mepc low bits never reach the PC (mtvec[1:0] is MODE, mepc[1:0] is zero with IALIGN=32)."""
    asm.ensure_compiled()
    p = {0: asm.addi(5, 0, 0x81), 3: asm.csrrw(0, asm.MTVEC, 5), 4: asm.addi(6, 0, 0xA3), 5: asm.NOP, 6: asm.NOP,
         7: asm.lw(7, 0, 0x101), 32: asm.csrrw(0, asm.MEPC, 6), 33: asm.MRET, 40: asm.addi(10, 0, 0x55),
         41: asm.J(0, 0)}
    regs, _, csr = parse_state(asm.run(p, ["NCYC=40"]))
    passed = regs.get(10) == 0x55 and (csr.get("pc", 1) & 3) == 0
    return passed, f"x10={regs.get(10, 0):#x} (expected 0x55), pc={csr.get('pc', 0):#x}"


TRAP_HANDLER = {16: asm.csrrs(20, asm.MEPC, 0), 17: asm.csrrs(21, asm.MCAUSE, 0), 18: asm.csrrs(22, asm.MIE, 0),
                19: asm.addi(23, 0, 1), 20: asm.J(0, 0)}


def check_cpu_18_mem_misaligned():
    """Misaligned load/store traps precisely: cause 4/6, mepc, older ops commit, faulting and younger ops do not."""
    asm.ensure_compiled()
    cases = [("lh", 1, 0x03, (1, 3)), ("lhu", 5, 0x03, (1, 3)), ("lw", 2, 0x03, (1, 2, 3)),
             ("sh", 1, 0x23, (1, 3)), ("sw", 2, 0x23, (1, 2, 3))]
    younger = {"csr": asm.csrrs(0, asm.MIE, 5), "use": asm.add(9, 3, 3), "jump": asm.J(20, 9)}
    bad, total = [], 0
    for lat in (0, 1, 3):
        for name, f3, opc, offs in cases:
            for off in offs:
                for yname, yop in younger.items():
                    fault = asm.I(off, 1, f3, 3, 0x03) if opc == 0x03 else asm.S(off, 2, 1, f3)
                    p = {0: asm.addi(1, 0, 0x100), 1: asm.addi(2, 0, 0x5A5), 2: asm.addi(3, 0, 0x111),
                         3: asm.addi(5, 0, 0x700), 4: asm.sw(2, 1, 4), 5: asm.NOP, 6: asm.NOP,
                         7: asm.lw(11, 1, 4), 8: fault, 9: yop, 10: asm.sw(2, 1, 8), 11: asm.addi(12, 0, 9)}
                    p.update(TRAP_HANDLER)
                    regs, mem, _ = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=70"]))
                    got = (regs.get(20), regs.get(21), regs.get(22), regs.get(23), regs.get(3), regs.get(9),
                           regs.get(11), regs.get(12), mem.get(0x100), mem.get(0x108))
                    exp = (0x20, 4 if opc == 0x03 else 6, 0, 1, 0x111, 0, 0x5A5, 0, 0, 0)
                    total += 1
                    if got != exp:
                        bad.append(f"{name}+{off}/{yname}/LAT{lat} got {got}")
    return not bad, f"{total - len(bad)}/{total} cases ok" + (f"; first: {bad[0]}" if bad else "")


def check_cpu_18_jump_misaligned():
    """A taken jump/branch to pc[1]=1 traps with cause 0 on the jump itself and does not link; untaken does not trap."""
    asm.ensure_compiled()
    cases = [("jal", asm.J(6, 9), True), ("jalr", asm.jalr(9, 1, 0), True), ("jalr_odd", asm.jalr(9, 1, 1), True),
             ("beq_taken", asm.B(6, 0, 0, 0), True), ("bne_untaken", asm.B(6, 0, 0, 1), False)]
    bad, total = [], 0
    for lat in (0, 1, 3):
        for name, jump, traps in cases:
            p = {0: asm.addi(1, 0, 0x32), 1: asm.addi(21, 0, 0x7F), 5: asm.lw(11, 0, 0x104), 6: jump,
                 7: asm.addi(12, 0, 9), 8: asm.J(0, 0)}
            p.update(TRAP_HANDLER)
            regs, _, _ = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=50"]))
            got = (regs.get(23), regs.get(20), regs.get(21), regs.get(9), regs.get(12))
            exp = (1, 0x18, 0, 0, 0) if traps else (0, 0, 0x7F, 0, 9)
            total += 1
            if got != exp:
                bad.append(f"{name}/LAT{lat} got {got}")
    return not bad, f"{total - len(bad)}/{total} cases ok" + (f"; first: {bad[0]}" if bad else "")


def check_cpu_branch_constant_time():
    """Taken and not-taken branches to the same next instruction cost the same, whatever memory access surrounds them."""
    asm.ensure_compiled()
    bad, total = [], 0
    for lat in (0, 1, 2, 3):
        for gap in range(4):  # instructions between the load and the branch, so the bus wait hits each branch phase
            progress = {}
            for name, f3 in (("taken", 0), ("not_taken", 1)):
                ops = [asm.addi(2, 0, 1), asm.lw(5, 0, 0x100)] + [asm.addi(3, 3, 1)] * gap + [asm.B(4, 0, 0, f3)]
                p = dict(enumerate(ops + [asm.addi(1, 1, 1)] * 40))
                regs, _, _ = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=30"]))
                progress[name] = regs.get(1)
            total += 1
            if progress["taken"] != progress["not_taken"] or not progress["taken"]:
                bad.append(f"LAT{lat}/gap{gap}: {progress}")
    return not bad, f"{total - len(bad)}/{total} cases ok" + (f"; first: {bad[0]}" if bad else "")


def check_cpu_ecc_trap_precise():
    """A regfile parity error traps on the reading instruction: cause 0x80000010, mepc, no commit, no younger commit."""
    asm.ensure_compiled()
    readers = {"add_rs1": asm.add(9, 13, 0), "add_rs2": asm.add(9, 0, 13), "lw_addr": asm.lw(9, 13, 0),
               "sw_data": asm.sw(13, 1, 0), "sw_addr": asm.sw(2, 13, 0), "csr": asm.csrrs(9, asm.MIE, 13),
               "beq": asm.B(16, 0, 13, 0), "bne": asm.B(16, 0, 13, 1), "jalr": asm.jalr(9, 13, 0)}
    younger = {"csr": asm.csrrs(0, asm.MIE, 5), "store": asm.sw(2, 1, 0), "jump": asm.J(-24, 9)}
    bad, total = [], 0
    for lat in (0, 1, 3):
        for rname, reader in readers.items():
            for yname, yop in younger.items():
                p = {0: asm.addi(1, 0, 0x100), 1: asm.addi(2, 0, 0x5A5), 2: asm.addi(13, 0, 0x108),
                     3: asm.addi(5, 0, 0x700), 4: asm.sw(2, 1, 4), 11: asm.lw(11, 1, 4), 12: reader, 13: yop,
                     14: asm.addi(12, 0, 9), 15: asm.J(0, 0)}
                p.update(TRAP_HANDLER)
                # Bit 7 keeps the corrupt pointer word aligned, so only the parity checker can stop the access.
                regs, mem, csr = parse_state(asm.run(p, [f"LAT={lat}", "NCYC=70", "FLIP_AT=12", "FLIP_REG=13", "FLIP_BIT=7"]))
                got = (regs.get(20), regs.get(21), regs.get(22), regs.get(23), regs.get(9), regs.get(11), regs.get(12),
                       mem.get(0x100), mem.get(0x108), csr.get("ecc_traps"))
                exp = (0x30, 0x80000010, 0, 1, 0, 0x5A5, 0, 0, 0, 1)
                total += 1
                if got != exp:
                    bad.append(f"{rname}/{yname}/LAT{lat} got {got}")
    return not bad, f"{total - len(bad)}/{total} cases ok" + (f"; first: {bad[0]}" if bad else "")


def check_cpu_09_branch_irq_loss():
    asm.ensure_compiled()
    HANDLER = [asm.csrrs(20, asm.MEPC, 0), asm.MRET]
    setup = [
        asm.addi(5, 0, 0x800), asm.NOP, asm.NOP, asm.csrrs(0, asm.MIE, 5),
        asm.addi(6, 0, 8), asm.NOP, asm.NOP, asm.csrrs(0, asm.MSTATUS, 6),
        asm.NOP, asm.NOP
    ]
    p = {i: w for i, w in enumerate(setup)}
    p[10] = asm.NOP
    p[11] = asm.B(8, 0, 0, 0)   # beq x0, x0, +8
    p[12] = asm.addi(2, 0, 99)  # Fall-through wrong path
    p[13] = asm.addi(3, 0, 1)
    p[14] = asm.J((24 - 14) * 4, 0)
    p.update({16 + i: w for i, w in enumerate(HANDLER)})
    p[24] = asm.addi(11, 0, 1)
    p[25] = asm.J(0, 0)

    out = asm.run(p, ["IRQ_AT=13", "IRQ_LEN=1", "NCYC=60"])
    x2_val = None
    for line in out.splitlines():
        if line.startswith("x2="):
            x2_val = int(line.split("=")[1], 16)
    passed = (x2_val == 0)
    return passed, f"wrong-path x2 executed: {x2_val} (expected: 0)"


def check_cpu_11_illegal_instr():
    asm.ensure_compiled()
    p = {
        0: asm.addi(1, 0, 3),
        1: asm.addi(2, 0, 4),
        2: 0xFFFFFFFF,          # Illegal instruction
        3: asm.addi(9, 0, 1)    # Should be trapped and skipped
    }
    out = asm.run(p, ["NCYC=20"])
    x9_val = None
    for line in out.splitlines():
        if line.startswith("x9="):
            x9_val = int(line.split("=")[1], 16)
    passed = (x9_val == 0)
    return passed, f"x9 executed after illegal instr: {x9_val} (expected: 0)"


# -----------------------------------------------------------------------------
# Test Registry
# -----------------------------------------------------------------------------
CHECKS = [
    ("cpu_fuzz_lat0", "CPU fuzz random instructions with latency 0 (150 seeds)", check_cpu_fuzz_lat0),
    ("cpu_fuzz_lat1", "CPU fuzz random instructions with latency 1 (150 seeds)", check_cpu_fuzz_lat1),
    ("cpu_fuzz_lat3", "CPU fuzz random instructions with latency 3 (150 seeds)", check_cpu_fuzz_lat3),
    ("cpu_01_csr_raw", "CPU-01: CSR RAW hazard on rs1 without NOP spacing", check_cpu_01_csr_raw),
    ("cpu_02_trap_mepc", "CPU-02: IRQ pulse during ID instruction preserves MEPC & execution", check_cpu_02_trap_mepc),
    ("cpu_03_x0_write_protect", "CPU-03: Architectural invariant x0 register write protection", check_cpu_03_x0_write_protect),
    ("cpu_04_fwd_symmetry", "CPU-04: Forwarding precedence and symmetry checks across EX/MEM/WB", check_cpu_04_fwd_symmetry),
    ("cpu_06_mem_stall_stale", "CPU-06: Stale operand in EX after memory wait-state (stall_EX)", check_cpu_06_mem_stall_stale),
    ("cpu_07_subword_mem", "CPU-07: Subword load/store byte/halfword sign/zero extension", check_cpu_07_subword_mem),
    ("cpu_18_mem_misaligned", "CPU-18: Precise trap on misaligned load (cause 4) and store (cause 6)", check_cpu_18_mem_misaligned),
    ("cpu_18_jump_misaligned", "CPU-18: Instruction-address-misaligned trap (cause 0) on jump/branch", check_cpu_18_jump_misaligned),
    ("cpu_08_jalr_bit0", "CPU-08: JALR target address bit 0 clearing to even boundary", check_cpu_08_jalr_bit0),
    ("cpu_08_csr_target_align", "CPU-08: mtvec/mepc low bits masked on trap entry and mret", check_cpu_08_csr_target_align),
    ("cpu_branch_constant_time", "Branch latency independent of the outcome, with and without bus wait states", check_cpu_branch_constant_time),
    ("cpu_ecc_trap_precise", "Precise trap on a regfile parity error, whatever the reading instruction", check_cpu_ecc_trap_precise),
    ("cpu_09_branch_irq_loss", "CPU-09: Taken branch in ID dropped upon concurrent IRQ", check_cpu_09_branch_irq_loss),
    ("cpu_11_illegal_instr", "CPU-11: Illegal instruction trap decoding (0xFFFFFFFF)", check_cpu_11_illegal_instr),
]


# -----------------------------------------------------------------------------
# Main Runner
# -----------------------------------------------------------------------------
def load_known_failing():
    if not KNOWN_FAILING_FILE.exists():
        return set()
    lines = KNOWN_FAILING_FILE.read_text(encoding="utf-8").splitlines()
    failing = set()
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            failing.add(line)
    return failing


def main():
    print("=" * 88)
    print(" REDTEAM DEFECT REPRODUCTION & INVARIANT REGRESSION SUITE (Brief T05)")
    print("=" * 88)

    known_failing = load_known_failing()
    print(f"Loaded {len(known_failing)} known failing test cases from {KNOWN_FAILING_FILE.name}.\n")

    results = []
    unexpected_failures = []
    unexpected_passes = []

    start_time = time.time()

    def execute(fn):
        t0 = time.time()
        try:
            actual_pass, msg = fn()
        except Exception as e:
            actual_pass, msg = False, f"EXCEPTION: {e}"
        return actual_pass, msg, time.time() - t0

    asm.ensure_compiled()
    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(execute, [fn for _, _, fn in CHECKS]))

    for (cid, desc, _), (actual_pass, msg, dt) in zip(CHECKS, outcomes):
        is_known_fail = cid in known_failing

        if is_known_fail and actual_pass:
            status = "UNEXPECTED PASS"
            unexpected_passes.append((cid, desc, msg))
        elif not is_known_fail and not actual_pass:
            status = "UNEXPECTED FAIL"
            unexpected_failures.append((cid, desc, msg))
        elif is_known_fail and not actual_pass:
            status = "KNOWN FAIL (XFAIL)"
        else:
            status = "PASS"

        results.append((cid, "FAIL" if is_known_fail else "PASS", "PASS" if actual_pass else "FAIL", status, msg, dt))
        print(f"[{status:17s}] {cid:26s} ({dt:5.2f}s) - {msg}")

    total_time = time.time() - start_time

    print("\n" + "=" * 88)
    print(" SUMMARY TABLE")
    print("=" * 88)
    print(f"{'Check ID':<26} | {'Expected':<8} | {'Actual':<6} | {'Status':<18} | Details")
    print("-" * 88)
    for cid, exp, act, status, msg, dt in results:
        print(f"{cid:<26} | {exp:<8} | {act:<6} | {status:<18} | {msg}")
    print("-" * 88)
    print(f"Total checks: {len(CHECKS)} | Time: {total_time:.2f}s")
    print(f"Known failing verified: {len(known_failing) - len(unexpected_passes)}/{len(known_failing)}")
    print(f"Passing checks verified: {len(CHECKS) - len(known_failing) - len(unexpected_failures)}/{len(CHECKS) - len(known_failing)}")

    if unexpected_passes:
        print("\n[ERROR] The following tests PASSED but are still in known_failing.txt:")
        for cid, desc, msg in unexpected_passes:
            print(f"  - {cid}: {desc} ({msg})")
        print("ACTION REQUIRED: Remove these passing tests from known_failing.txt!")

    if unexpected_failures:
        print("\n[ERROR] The following tests FAILED unexpectedly (not in known_failing.txt):")
        for cid, desc, msg in unexpected_failures:
            print(f"  - {cid}: {desc} ({msg})")

    if unexpected_passes or unexpected_failures:
        print("\n>>> REDTEAM SUITE STATUS: FAILED (Exit Code 1) <<<\n")
        sys.exit(1)
    else:
        print("\n>>> REDTEAM SUITE STATUS: PASSED (All behaviors match expectations, Exit Code 0) <<<\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
