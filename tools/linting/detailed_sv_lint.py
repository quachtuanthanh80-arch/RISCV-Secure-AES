r"""
Detailed SystemVerilog & Verilog Linter, Syntax & Elaboration Checker
Powered by pyslang.
Scans all design units and testbenches in D:\NCKH (excluding external repositories).
"""

import sys
import os
from pathlib import Path
import pyslang

workspace = Path(__file__).resolve().parent.parent.parent

# Collect HDL files strictly from rtl/ and tb/sv_tb/
hdl_files = []
for scan_dir in [workspace / "rtl", workspace / "tb" / "sv_tb"]:
    if scan_dir.exists():
        for root, dirs, files in os.walk(scan_dir):
            if any(ignore in root for ignore in ['.vscode', '.git', '.Xil', 'sim_build', '__pycache__', 'synth', 'docs', 'paper', 'tailieuthamkhao', 'hwsec-repos']):
                continue
            for f in files:
                if f.endswith('.v') or f.endswith('.sv'):
                    hdl_files.append(os.path.join(root, f))

hdl_files = sorted(hdl_files)

print("=" * 80)
print("1. FILE-BY-FILE SYNTAX & PREPROCESSOR PARSE CHECK")
print("=" * 80)

syntax_errors = 0
for f in hdl_files:
    rel_path = os.path.relpath(f, workspace)
    tree = pyslang.SyntaxTree.fromFile(f)
    diags = [d for d in tree.diagnostics if d.isError()]
    if diags:
        print(f"[FAILED] {rel_path}: {len(diags)} diagnostic(s)")
        for d in diags:
            print(f"    Line {d.location}: {d.message}")
            syntax_errors += 1
    else:
        print(f"[CLEAN ] {rel_path}")

print(f"\nTotal Syntax / Local Parse Errors: {syntax_errors}\n")

print("=" * 80)
print("2. MULTI-MODULE ELABORATION, TYPE & DECLARATION CHECK")
print("=" * 80)

# Target 1: Full SoC (top_module)
print("\n--- Target 1: SoC Integration (top_module) ---")
soc_files = [
    str(workspace / "rtl" / "security" / "rst_glitch_filter.sv"),
    str(workspace / "rtl" / "top" / "top_module.v"),
    str(workspace / "rtl" / "mac" / "secure_mac_sva.sv"),
    str(workspace / "rtl" / "mac" / "ewma_tracker_sva.sv"),
    str(workspace / "rtl" / "mac" / "ewma_tracker.sv"),
    str(workspace / "rtl" / "mac" / "secure_mac.v"),
    str(workspace / "rtl" / "cpu" / "riscv_cpu.sv"),
    str(workspace / "rtl" / "cpu" / "imem.sv"),
    str(workspace / "rtl" / "cpu" / "dmem.sv"),
    str(workspace / "rtl" / "cpu" / "pipe_if_id.sv"),
    str(workspace / "rtl" / "cpu" / "instruction_decoder.sv"),
    str(workspace / "rtl" / "cpu" / "control_unit.sv"),
    str(workspace / "rtl" / "cpu" / "regfile.sv"),
    str(workspace / "rtl" / "cpu" / "branch_cmp.sv"),
    str(workspace / "rtl" / "cpu" / "pipe_id_ex.sv"),
    str(workspace / "rtl" / "cpu" / "alu.sv"),
    str(workspace / "rtl" / "cpu" / "pipe_ex_mem.sv"),
    str(workspace / "rtl" / "cpu" / "pipe_mem_wb.sv"),
    str(workspace / "rtl" / "cpu" / "hazard_unit.sv"),
    str(workspace / "rtl" / "cpu" / "hazard_unit_sva.sv"),
]

comp_soc = pyslang.Compilation()
for fn in soc_files:
    if os.path.exists(fn):
        comp_soc.addSyntaxTree(pyslang.SyntaxTree.fromFile(fn))

diags_soc = comp_soc.getAllDiagnostics()
errs_soc = [d for d in diags_soc if d.isError()]
rep_soc = pyslang.DiagnosticEngine.reportAll(comp_soc.sourceManager, diags_soc)
if errs_soc:
    print(f"  FAILED: {len(errs_soc)} errors in SoC modules!")
    if rep_soc and rep_soc.strip():
        print(rep_soc)
else:
    print("  PASS: 0 errors across all SoC modules!")

# Target 2: ALU Standalone Wrapper (alu_top)
print("\n--- Target 2: ALU Top Wrapper (alu_top) ---")
comp_alu = pyslang.Compilation()
comp_alu.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "top" / "alu_top.sv")))
comp_alu.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "cpu" / "alu.sv")))
comp_alu.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "cpu" / "control_unit.sv")))
diags_alu = comp_alu.getAllDiagnostics()
errs_alu = [d for d in diags_alu if d.isError()]
rep_alu = pyslang.DiagnosticEngine.reportAll(comp_alu.sourceManager, diags_alu)
if errs_alu:
    print(f"  FAILED: {len(errs_alu)} errors in alu_top!")
    if rep_alu and rep_alu.strip():
        print(rep_alu)
else:
    print("  PASS: 0 errors in alu_top!")

# Target 3: Secure MAC SystemVerilog Testbench (tb_secure_mac)
print("\n--- Target 3: Secure MAC SV Testbench (tb_secure_mac) ---")
comp_tb = pyslang.Compilation()
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "security" / "rst_glitch_filter.sv")))
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "mac" / "secure_mac_sva.sv")))
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "mac" / "ewma_tracker_sva.sv")))
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "mac" / "ewma_tracker.sv")))
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "rtl" / "mac" / "secure_mac.v")))
comp_tb.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(workspace / "tb" / "sv_tb" / "tb_secure_mac.sv")))
diags_tb = comp_tb.getAllDiagnostics()
errs_tb = [d for d in diags_tb if d.isError()]
rep_tb = pyslang.DiagnosticEngine.reportAll(comp_tb.sourceManager, diags_tb)
if errs_tb:
    print(f"  FAILED: {len(errs_tb)} errors in tb_secure_mac!")
    if rep_tb and rep_tb.strip():
        print(rep_tb)
else:
    print("  PASS: 0 errors in tb_secure_mac!")

total_err = syntax_errors + len(errs_soc) + len(errs_alu) + len(errs_tb)
sys.exit(1 if total_err > 0 else 0)
