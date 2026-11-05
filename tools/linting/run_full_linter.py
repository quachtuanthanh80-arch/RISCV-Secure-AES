r"""
SystemVerilog Linter & Elaboration Checker using PySlang.
Validates all RTL modules and testbenches against language syntax and semantic rules.
Scans exclusively project files via rtl/filelists/ (never third-party repos).
Checks both Simulation and Synthesis (+define+SYNTHESIS) modes.
Exits 1 if any syntax or semantic error is found, 0 if clean.
"""

import sys
import os
from pathlib import Path
import pyslang

workspace = Path(__file__).resolve().parent.parent.parent


def read_filelist(fpath):
    lines = []
    if not fpath.exists():
        print(f"[ERROR] Filelist not found: {fpath}", file=sys.stderr)
        return []
    for line in fpath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("//") and not line.startswith("#"):
            lines.append(workspace / line)
    return lines


def run_linter():
    errors = 0
    warnings = 0

    sim_f = workspace / "rtl" / "filelists" / "sim.f"
    synth_f = workspace / "rtl" / "filelists" / "synth.f"

    sim_files = read_filelist(sim_f)
    synth_files = read_filelist(synth_f)

    # Check missing files
    for f in sim_files:
        if not f.exists():
            print(f"[ERROR] Missing file in sim.f: {f}", file=sys.stderr)
            errors += 1

    for f in synth_files:
        if not f.exists():
            print(f"[ERROR] Missing file in synth.f: {f}", file=sys.stderr)
            errors += 1

    # Also include standalone sv testbenches
    sv_tb_dir = workspace / "tb" / "sv_tb"
    sv_tb_files = sorted(list(sv_tb_dir.glob("*.sv"))) if sv_tb_dir.exists() else []

    all_project_files = sorted(list(set(sim_files + synth_files + sv_tb_files)))
    print(f"Total project files to check: {len(all_project_files)}\n")

    # Phase 1: Isolated Syntax & Local Parse Check
    print("=" * 80)
    print("PHASE 1: FILE-BY-FILE SYNTAX & LOCAL PARSE CHECK")
    print("=" * 80)

    for f in all_project_files:
        rel_path = f.relative_to(workspace)
        try:
            tree = pyslang.SyntaxTree.fromFile(str(f))
            diags = [d for d in tree.diagnostics if d.isError()]
            warn_diags = [d for d in tree.diagnostics if not d.isError()]
            warnings += len(warn_diags)
            if diags:
                errors += len(diags)
                print(f"[ISSUES FOUND ({len(diags)})] {rel_path}")
                for d in diags:
                    print(f"    -> {d}")
            else:
                print(f"[PASSED (Clean)      ] {rel_path}")
        except Exception as e:
            print(f"[CRITICAL ERROR      ] {rel_path}: {e}")
            errors += 1

    # Phase 2: Full Compilation & Elaboration Check
    print("\n" + "=" * 80)
    print("PHASE 2: FULL COMPILATION & ELABORATION CHECK")
    print("=" * 80)

    def elaborate_target(name, file_list, defines=None):
        nonlocal errors, warnings
        print(f"\n--- Checking Target: {name} ---")
        comp = pyslang.Compilation()
        bag = pyslang.Bag()
        if defines:
            po = pyslang.PreprocessorOptions()
            po.predefines = defines
            bag.preprocessorOptions = po

        sm = pyslang.SourceManager()
        for fn in file_list:
            if not fn.exists():
                print(f"[ERROR] File does not exist: {fn}", file=sys.stderr)
                errors += 1
                continue
            comp.addSyntaxTree(pyslang.SyntaxTree.fromFile(str(fn), sm, bag))

        diags = comp.getAllDiagnostics()
        err_diags = [d for d in diags if d.isError()]
        warn_diags = [d for d in diags if not d.isError()]
        warnings += len(warn_diags)

        rep = pyslang.DiagnosticEngine.reportAll(comp.sourceManager, diags)
        if err_diags:
            errors += len(err_diags)
            print(f"[FAIL] {name}: {len(err_diags)} error(s), {len(warn_diags)} warning(s)!")
            if rep and rep.strip():
                print(rep)
        else:
            print(f"[PASS] {name}: 0 errors ({len(warn_diags)} warnings) across {len(file_list)} files.")

    # 1. top_module_axi in Simulation Mode (with SVA)
    elaborate_target("1. top_module_axi (Simulation Mode)", sim_files, defines=None)

    # 2. top_module_axi in Synthesis Mode (+define+SYNTHESIS)
    elaborate_target("2. top_module_axi (Synthesis Mode)", synth_files, defines=["SYNTHESIS"])

    # 3. top_module in Simulation Mode
    top_sim = [f for f in sim_files if "axi" not in f.name and "dmem_axi" not in f.name]
    elaborate_target("3. top_module (Simulation Mode)", top_sim, defines=None)

    # 4. top_module in Synthesis Mode
    top_synth = [f for f in synth_files if "axi" not in f.name and "dmem_axi" not in f.name]
    elaborate_target("4. top_module (Synthesis Mode)", top_synth, defines=["SYNTHESIS"])

    # 5. alu_top standalone
    elaborate_target("5. alu_top Standalone", [
        workspace / "rtl" / "top" / "alu_top.sv",
        workspace / "rtl" / "cpu" / "alu.sv",
        workspace / "rtl" / "cpu" / "control_unit.sv",
    ])

    # 6. tb_secure_mac testbench
    elaborate_target("6. tb_secure_mac Testbench", [
        workspace / "rtl" / "security" / "rst_glitch_filter.sv",
        workspace / "rtl" / "mac" / "secure_mac_sva.sv",
        workspace / "rtl" / "mac" / "ewma_tracker_sva.sv",
        workspace / "rtl" / "mac" / "ewma_tracker.sv",
        workspace / "rtl" / "mac" / "secure_mac.v",
        workspace / "tb" / "sv_tb" / "tb_secure_mac.sv",
    ])

    print("\n" + "=" * 80)
    print(f"LINTER SUMMARY: {errors} Errors, {warnings} Warnings")
    print("=" * 80)
    if errors > 0:
        print(f"[FAIL] PySlang RTL Linter failed with {errors} error(s)!")
        sys.exit(1)
    else:
        print("[SUCCESS] All RTL files and targets elaborated cleanly (0 errors)!\n")
        sys.exit(0)


if __name__ == "__main__":
    run_linter()
