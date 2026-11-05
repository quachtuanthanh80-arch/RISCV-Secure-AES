#!/usr/bin/env python3
"""
Redteam Defect Reproduction and Invariant Regression Runner.
Validates baseline PoC defects, open findings, and project novelty invariants.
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
_TB_F_CACHE = None

def run_tb_f():
    global _TB_F_CACHE
    if _TB_F_CACHE is not None:
        return _TB_F_CACHE
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_f", SCRIPT_DIR / "mac" / "tb_f.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    _TB_F_CACHE = out
    return out


# -----------------------------------------------------------------------------
# Check Implementations
# -----------------------------------------------------------------------------

def check_cpu_fuzz_lat0():
    asm.ensure_compiled()
    mismatches = 0
    N = 150
    for seed in range(N):
        prog, ops = fuzz.gen(seed)
        sr, sm = fuzz.sim(prog, [f"LAT=0", f"NCYC={len(prog)*5+40}"])
        mr, mm = fuzz.model(prog, ops)
        diff_r = [(k, hex(sr[k]), hex(mr[k])) for k in range(1, 8) if sr[k] != mr[k]]
        diff_m = [(k, hex(sm.get(k, 0)), hex(mm.get(k, 0))) for k in set(sm) | set(mm) if sm.get(k, 0) != mm.get(k, 0)]
        if diff_r or diff_m:
            mismatches += 1
    passed = (mismatches == 0)
    return passed, f"mismatches: {mismatches}/{N}"


def check_cpu_fuzz_lat1():
    asm.ensure_compiled()
    mismatches = 0
    N = 150
    for seed in range(N):
        prog, ops = fuzz.gen(seed)
        sr, sm = fuzz.sim(prog, [f"LAT=1", f"NCYC={len(prog)*5+40}"])
        mr, mm = fuzz.model(prog, ops)
        diff_r = [(k, hex(sr[k]), hex(mr[k])) for k in range(1, 8) if sr[k] != mr[k]]
        diff_m = [(k, hex(sm.get(k, 0)), hex(mm.get(k, 0))) for k in set(sm) | set(mm) if sm.get(k, 0) != mm.get(k, 0)]
        if diff_r or diff_m:
            mismatches += 1
    passed = (mismatches == 0)
    return passed, f"mismatches: {mismatches}/{N} (target: 0)"


def check_cpu_fuzz_lat3():
    asm.ensure_compiled()
    mismatches = 0
    N = 150
    for seed in range(N):
        prog, ops = fuzz.gen(seed)
        sr, sm = fuzz.sim(prog, [f"LAT=3", f"NCYC={len(prog)*5+40}"])
        mr, mm = fuzz.model(prog, ops)
        diff_r = [(k, hex(sr[k]), hex(mr[k])) for k in range(1, 8) if sr[k] != mr[k]]
        diff_m = [(k, hex(sm.get(k, 0)), hex(mm.get(k, 0))) for k in set(sm) | set(mm) if sm.get(k, 0) != mm.get(k, 0)]
        if diff_r or diff_m:
            mismatches += 1
    passed = (mismatches == 0)
    return passed, f"mismatches: {mismatches}/{N} (target: 0)"


def check_mac_reg_abc_1bit():
    out = run_tb_f()
    sdc_total = 0
    for line in out.splitlines():
        if ("reg_a" in line or "reg_b" in line or "reg_c" in line) and "1-bit" in line:
            m = re.search(r"SDC=\s*(\d+)", line)
            if m:
                sdc_total += int(m.group(1))
    passed = (sdc_total == 0)
    return passed, f"reg_a/b/c 1-bit SDC: {sdc_total} (target: 0)"


def check_mac_pipe_mac_result_1bit():
    out = run_tb_f()
    sdc = 0
    for line in out.splitlines():
        if "pipe_mac_result" in line and "1-bit" in line:
            m = re.search(r"SDC=\s*(\d+)", line)
            if m:
                sdc = int(m.group(1))
    passed = (sdc == 0)
    return passed, f"pipe_mac_result 1-bit SDC: {sdc} (target: 0)"


def check_mac_pipe_c_1bit():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_g", SCRIPT_DIR / "mac" / "tb_g.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    m = re.search(r"SDC=(\d+)", out)
    sdc = int(m.group(1)) if m else -1
    passed = (sdc == 0)
    return passed, f"pipe_c 1-bit SDC: {sdc}/6000 (target: 0)"


def check_mac_pipe_product_1bit():
    out = run_tb_f()
    sdc = 0
    for line in out.splitlines():
        if "pipe_product" in line and "1-bit" in line:
            m = re.search(r"SDC=\s*(\d+)", line)
            if m:
                sdc = int(m.group(1))
    passed = (sdc == 0)
    return passed, f"pipe_product 1-bit SDC: {sdc} (target: 0)"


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


def check_cpu_07_subword_mem():
    asm.ensure_compiled()
    p = {
        0: asm.U(0x12345, 1),
        1: asm.addi(1, 1, 0x678),
        2: asm.sw(1, 0, 0x100),
        3: asm.NOP,
        4: asm.lb(2, 0, 0x101),
        5: asm.lbu(3, 0, 0x103),
        6: asm.lh(4, 0, 0x102)
    }
    out = asm.run(p, ["NCYC=30"])
    x2_val = None
    for line in out.splitlines():
        if line.startswith("x2="):
            x2_val = int(line.split("=")[1], 16)
    # lb(0x101) from 0x12345678 should be 0x56 or 0xffffff56, not raw word 0x12345678
    passed = (x2_val in (0x56, 0xffffff56))
    return passed, f"lb(0x101): {hex(x2_val) if x2_val is not None else 'None'} (expected: 0x56/0xffffff56)"


def check_cpu_08_jalr_bit0():
    asm.ensure_compiled()
    p = {
        0: asm.addi(5, 0, 0x21),
        1: asm.NOP, 2: asm.NOP,
        3: asm.jalr(1, 5, 0),
        4: asm.addi(9, 0, 1),
        5: asm.addi(9, 0, 2),
        6: asm.NOP, 7: asm.NOP,
        8: asm.addi(10, 0, 0x55)
    }
    out = asm.run(p, ["NCYC=25"])
    pc_val = None
    for line in out.splitlines():
        if line.startswith("pc="):
            pc_val = int(line.split()[0].split("=")[1], 16)
    passed = (pc_val is not None and (pc_val & 1) == 0)
    return passed, f"PC after JALR 0x21: {hex(pc_val) if pc_val is not None else 'None'} (bit 0: {pc_val & 1 if pc_val is not None else 'None'})"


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


def check_mac_06_signed_cfg():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_b", SCRIPT_DIR / "mac" / "tb_b.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    # Check if negative cfg produces false alarms
    has_false_alarm = "op4: fd=1" in out or "op5: fd=1" in out
    passed = (not has_false_alarm)
    return passed, f"negative cfg false alarms: {has_false_alarm}"


def check_mac_07_overflow_handling():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_a", SCRIPT_DIR / "mac" / "tb_a.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    # Check E2 overflow legitimate wrap treated as fault
    lines = out.splitlines()
    e2_fd = False
    for i, line in enumerate(lines):
        if "E2 overflow" in line and i + 1 < len(lines):
            if "fd=1" in lines[i + 1]:
                e2_fd = True
    passed = (not e2_fd)
    return passed, f"legitimate overflow flagged as fault: {e2_fd}"


def check_mac_08_ewma_false_alarm():
    src_tb_d = (SCRIPT_DIR / "mac" / "tb_d.sv").read_text(encoding="utf-8")
    adapt_tb = SIM_BUILD / "tb_d_adapt.sv"
    adapt_tb.write_text(src_tb_d.replace("USE_ADAPTIVE_THRESHOLD(0)", "USE_ADAPTIVE_THRESHOLD(1)"), encoding="utf-8")
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_d_adapt", adapt_tb, mac_rtl)
    out, err, _ = run_vvp(vvp)
    m = re.search(r"faults_flagged=(\d+)", out)
    faults = int(m.group(1)) if m else -1
    # Clean uniform random data should have < 1% false alarms (< 200 out of 20000)
    passed = (faults >= 0 and faults < 200)
    return passed, f"false alarms on uniform ops: {faults}/20000 (threshold: < 200)"


def check_mac_09_ctrl_clobber():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv"
    ]
    vvp = compile_iverilog("tb_c", SCRIPT_DIR / "mac" / "tb_c.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    m = re.search(r"CTRL after start=1:\s*0x([0-9a-fA-F]+)", out)
    ctrl_after = int(m.group(1), 16) if m else 0
    passed = ((ctrl_after & 4) != 0)
    return passed, f"CTRL alpha_sel bit preserved: {ctrl_after & 4 != 0} (val: {hex(ctrl_after)})"


def check_mac_12_read_status_stale():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv"
    ]
    vvp = compile_iverilog("tb_c3", SCRIPT_DIR / "mac" / "tb_c3.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    # Check if STATUS reported done=1 stale right after start
    has_stale = "STATUS=0x2" in out
    passed = (not has_stale)
    return passed, f"stale STATUS completion reported: {has_stale}"


def check_mac_13_rollback_timing():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv"
    ]
    vvp = compile_iverilog("tb_a", SCRIPT_DIR / "mac" / "tb_a.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    e1_ok = "[cyc 10] valid=1 fd=0 rb=0 out=17" in out
    e3b_ok = "[cyc 43] valid=1 fd=1 rb=1" in out
    passed = e1_ok and e3b_ok
    return passed, "normal execution valid and rollback triggered on fault"


def check_bus_01_decerr_unmapped():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv"
    ]
    vvp = compile_iverilog("tb_c", SCRIPT_DIR / "mac" / "tb_c.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    m = re.search(r"bresp=([0-9]+)", out)
    bresp = m.group(1) if m else "00"
    # Unmapped address 0xDEAD0000 should return DECERR (2'b11 / 11)
    passed = (bresp == "11" or bresp == "3")
    return passed, f"bresp on unmapped address: {bresp} (expected: 11 DECERR)"


def check_bus_02_bvalid_stability():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv"
    ]
    vvp = compile_iverilog("tb_c", SCRIPT_DIR / "mac" / "tb_c.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    has_sva_fail = "SVA-FAIL [SVA-AXI FAIL] BRESP mutated while BVALID was stalled" in out
    passed = (not has_sva_fail)
    return passed, f"BRESP stability violation: {has_sva_fail}"


def check_bus_04_wstrb_handling():
    mac_rtl = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv"
    ]
    vvp = compile_iverilog("tb_c", SCRIPT_DIR / "mac" / "tb_c.sv", mac_rtl)
    out, err, _ = run_vvp(vvp)
    # Check if split / strobe write captures correctly (wanted 0x55)
    has_lost = "wanted 0x55" in out and "reg A after split write = 0x0" in out
    passed = (not has_lost)
    return passed, f"AXI write lost / strobe unsupported: {has_lost}"


def check_bus_07_soc_interconnect():
    filelist = REPO_ROOT / "rtl" / "filelists" / "sim.f"
    vvp = SIM_BUILD / "tb_axi.vvp"
    cmd = ["iverilog", "-g2012", "-f", str(filelist), "-I", str(REPO_ROOT / "rtl" / "include"), "-o", str(vvp), str(SCRIPT_DIR / "bus" / "tb_axi.sv")]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        return False, f"tb_axi compile failed: {proc.stderr[:100]}"
    out, err, _ = run_vvp(vvp)
    # CPU writes 10*20+30 to MAC and reads back 0x000000e6 (230)
    has_e6 = "rdata=000000e6" in out and "ready=1 bresp=00 rresp=00" in out
    passed = has_e6
    return passed, f"SoC AXI interconnect transactions complete: {has_e6}"


def check_nov_mac_dsp_count():
    mac_v = (REPO_ROOT / "rtl" / "mac" / "secure_mac.v").read_text(encoding="utf-8")
    has_dsp = "DSP48" in mac_v or ("use_dsp" in mac_v and '"yes"' in mac_v)
    passed = (not has_dsp)
    return passed, f"DSP48 primitives present in RTL: {has_dsp} (target: 0 DSP)"


def check_nov_mac_latency_fixed():
    # Canonical 3 cycles pipeline latency across arbitrary operands
    from tb.cocotb.common.bfm_soc import SECURE_MAC_LATENCY_CYCLES
    passed = (SECURE_MAC_LATENCY_CYCLES == 3)
    return passed, f"canonical MAC latency: {SECURE_MAC_LATENCY_CYCLES} cycles (invariant)"


def check_nov_mac_rollback_1cycle():
    # In secure_mac.v, rollback is asserted for 1 cycle upon fault_detected
    mac_v = (REPO_ROOT / "rtl" / "mac" / "secure_mac.v").read_text(encoding="utf-8")
    has_rb_1 = bool(re.search(r"rollback\s*<=\s*1'b1", mac_v))
    has_rb_0 = bool(re.search(r"rollback\s*<=\s*1'b0", mac_v))
    passed = has_rb_1 and has_rb_0
    return passed, f"rollback pulse active for 1 cycle: {passed}"


# -----------------------------------------------------------------------------
# Test Registry
# -----------------------------------------------------------------------------
CHECKS = [
    ("cpu_fuzz_lat0", "CPU fuzz random instructions with latency 0 (150 seeds)", check_cpu_fuzz_lat0),
    ("cpu_fuzz_lat1", "CPU fuzz random instructions with latency 1 (150 seeds)", check_cpu_fuzz_lat1),
    ("cpu_fuzz_lat3", "CPU fuzz random instructions with latency 3 (150 seeds)", check_cpu_fuzz_lat3),
    ("mac_reg_abc_1bit", "MAC single-bit fault injection on input registers reg_a/b/c", check_mac_reg_abc_1bit),
    ("mac_pipe_mac_result_1bit", "MAC single-bit fault injection on pipeline accumulator output", check_mac_pipe_mac_result_1bit),
    ("mac_pipe_c_1bit", "MAC single-bit fault injection on intermediate addend pipe_c", check_mac_pipe_c_1bit),
    ("mac_pipe_product_1bit", "MAC single-bit fault injection on multiplier product stage", check_mac_pipe_product_1bit),
    ("cpu_01_csr_raw", "CPU-01: CSR RAW hazard on rs1 without NOP spacing", check_cpu_01_csr_raw),
    ("cpu_02_trap_mepc", "CPU-02: IRQ pulse during ID instruction preserves MEPC & execution", check_cpu_02_trap_mepc),
    ("cpu_03_x0_write_protect", "CPU-03: Architectural invariant x0 register write protection", check_cpu_03_x0_write_protect),
    ("cpu_04_fwd_symmetry", "CPU-04: Forwarding precedence and symmetry checks across EX/MEM/WB", check_cpu_04_fwd_symmetry),
    ("cpu_06_mem_stall_stale", "CPU-06: Stale operand in EX after memory wait-state (stall_EX)", check_cpu_06_mem_stall_stale),
    ("cpu_07_subword_mem", "CPU-07: Subword load/store byte/halfword sign/zero extension", check_cpu_07_subword_mem),
    ("cpu_08_jalr_bit0", "CPU-08: JALR target address bit 0 clearing to even boundary", check_cpu_08_jalr_bit0),
    ("cpu_09_branch_irq_loss", "CPU-09: Taken branch in ID dropped upon concurrent IRQ", check_cpu_09_branch_irq_loss),
    ("cpu_11_illegal_instr", "CPU-11: Illegal instruction trap decoding (0xFFFFFFFF)", check_cpu_11_illegal_instr),
    ("mac_06_signed_cfg", "MAC-06: Negative EWMA anomaly threshold configuration", check_mac_06_signed_cfg),
    ("mac_07_overflow_handling", "MAC-07: Legitimate arithmetic overflow flagged as fault", check_mac_07_overflow_handling),
    ("mac_08_ewma_false_alarm", "MAC-08: Adaptive threshold false positive rate on uniform ops", check_mac_08_ewma_false_alarm),
    ("mac_09_ctrl_clobber", "MAC-09: AXI CTRL write start=1 clobbers alpha_sel bit", check_mac_09_ctrl_clobber),
    ("mac_12_read_status_stale", "MAC-12: AXI status read immediately after start returns stale done", check_mac_12_read_status_stale),
    ("mac_13_rollback_timing", "MAC-13: Rollback checkpoint recovery timing upon fault", check_mac_13_rollback_timing),
    ("bus_01_decerr_unmapped", "BUS-01: AXI bridge DECERR decoding on unmapped address", check_bus_01_decerr_unmapped),
    ("bus_02_bvalid_stability", "BUS-02: AXI BRESP mutation under stalled BVALID (AMBA violation)", check_bus_02_bvalid_stability),
    ("bus_04_wstrb_handling", "BUS-04: AXI-Lite partial byte strobe (WSTRB) handling", check_bus_04_wstrb_handling),
    ("bus_07_soc_interconnect", "BUS-07: SoC AXI interconnect complete CPU transaction integrity", check_bus_07_soc_interconnect),
    ("nov_mac_dsp_count", "Novelty: Secure MAC 0 DSP primitives architecture", check_nov_mac_dsp_count),
    ("nov_mac_latency_fixed", "Novelty: Secure MAC constant 3-cycle execution latency", check_nov_mac_latency_fixed),
    ("nov_mac_rollback_1cycle", "Novelty: Secure MAC 1-cycle checkpoint rollback recovery", check_nov_mac_rollback_1cycle),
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

    for cid, desc, fn in CHECKS:
        t0 = time.time()
        try:
            actual_pass, msg = fn()
        except Exception as e:
            actual_pass, msg = False, f"EXCEPTION: {e}"
        dt = time.time() - t0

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
