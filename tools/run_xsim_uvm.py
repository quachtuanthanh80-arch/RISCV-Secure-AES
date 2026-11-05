"""
Runner script for Xilinx xsim SystemVerilog UVM and Concurrent SVA.
Executes xvlog, xelab, and xsim with UVM 1.2, parses output logs,
verifies concurrent assertion properties, and checks coverage metrics.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows console
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent


def find_vivado_bin():
    """Finds Vivado bin directory containing xvlog, xelab, and xsim."""
    candidates = [
        os.environ.get("VIVADO_BIN"),
        "C:/AMDDesignTools/2026.1/Vivado/bin",
        "C:/Xilinx/Vivado/2024.1/bin",
    ]
    for c in candidates:
        if c and Path(c).exists() and (Path(c) / "xvlog.bat").exists():
            return Path(c)

    # Check PATH
    xv = shutil.which("xvlog") or shutil.which("xvlog.bat")
    if xv:
        return Path(xv).parent

    return None


def run_xsim_uvm(test_name: str = "mac_axi_test") -> int:
    vivado_bin = find_vivado_bin()
    if not vivado_bin:
        print("[SKIP] Vivado / xsim installation not found. Skipping SV-UVM flow.")
        return 0

    xvlog = str(vivado_bin / "xvlog.bat")
    xelab = str(vivado_bin / "xelab.bat")
    xsim = str(vivado_bin / "xsim.bat")

    build_dir = REPO_ROOT / "sim_build" / "xsim_uvm"
    build_dir.mkdir(parents=True, exist_ok=True)

    includes = [
        REPO_ROOT / "tb" / "sv_uvm" / "env",
        REPO_ROOT / "tb" / "sv_uvm" / "seq",
        REPO_ROOT / "tb" / "sv_uvm" / "test",
        REPO_ROOT / "rtl" / "include",
    ]

    sources = [
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v",
        REPO_ROOT / "rtl" / "cpu" / "hazard_unit.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "props" / "axi_props.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "props" / "mac_props.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "props" / "hazard_props.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "props" / "bind_props.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "env" / "axil_if.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "tb_uvm_pkg.sv",
        REPO_ROOT / "tb" / "sv_uvm" / "top" / "tb_top.sv",
    ]

    for s in sources:
        if not s.exists():
            print(f"[ERROR] Source file not found: {s}", file=sys.stderr)
            return 1

    print("=" * 80)
    print("STEP 1: Compiling RTL and SV-UVM Testbench with xvlog...")
    print("=" * 80)

    xvlog_cmd = [xvlog, "-sv", "-L", "uvm", "--uvm_version", "1.2"]
    for inc in includes:
        xvlog_cmd.extend(["-i", str(inc)])
    for src in sources:
        xvlog_cmd.append(str(src))

    r_vlog = subprocess.run(
        xvlog_cmd,
        cwd=build_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    print(r_vlog.stdout)
    if r_vlog.stderr:
        print(r_vlog.stderr, file=sys.stderr)
    if r_vlog.returncode != 0:
        print("[FAIL] xvlog compilation failed!", file=sys.stderr)
        return 1

    print("\n" + "=" * 80)
    print("STEP 2: Elaborating Snapshot with xelab...")
    print("=" * 80)

    snap_name = "snap_mac_axi"
    xelab_cmd = [
        xelab, "tb_top",
        "-L", "uvm",
        "-timescale", "1ns/1ps",
        "-s", snap_name
    ]

    r_elab = subprocess.run(
        xelab_cmd,
        cwd=build_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    print(r_elab.stdout)
    if r_elab.stderr:
        print(r_elab.stderr, file=sys.stderr)
    if r_elab.returncode != 0:
        print("[FAIL] xelab elaboration failed!", file=sys.stderr)
        return 1

    print("\n" + "=" * 80)
    print("STEP 3: Simulating with xsim...")
    print("=" * 80)

    xsim_cmd = [
        xsim, snap_name,
        "-R"
    ]

    r_sim = subprocess.run(
        xsim_cmd,
        cwd=build_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    sim_log = r_sim.stdout + ("\n" + r_sim.stderr if r_sim.stderr else "")
    print(sim_log)

    # Save log file for reference
    log_out = build_dir / "xsim_uvm.log"
    log_out.write_text(sim_log, encoding="utf-8")

    print("\n" + "=" * 80)
    print("STEP 4: Analyzing Log for UVM Errors and Assertions (Rule 4)...")
    print("=" * 80)

    # 1. Check for UVM Report Summary
    uvm_report_found = ("--- UVM Report Summary ---" in sim_log) or ("** Report counts by severity" in sim_log)
    if not uvm_report_found:
        print("[FAIL] Simulation crashed or terminated prematurely: No UVM Report Summary found!", file=sys.stderr)
        return 1

    # 2. Check for UVM_ERROR / UVM_FATAL
    error_match = re.search(r"UVM_ERROR\s*:\s*(\d+)", sim_log)
    fatal_match = re.search(r"UVM_FATAL\s*:\s*(\d+)", sim_log)

    uvm_errors = int(error_match.group(1)) if error_match else 0
    uvm_fatals = int(fatal_match.group(1)) if fatal_match else 0

    # 3. Check for raw ERROR / SVA-FAIL in log
    sva_errors = len(re.findall(r"\[SVA-FAIL\]", sim_log))
    raw_errors = [
        line for line in sim_log.splitlines()
        if re.search(r"^(ERROR|Error):", line) and not line.startswith("ERROR: [XSIM 43-")
    ]

    # 4. Check Cover Property hits and reports
    cover_reports = re.findall(r"\[COVER_REPORT\]\s+([\w\.]+)\s*=\s*(HIT|UNHIT)", sim_log)
    cov_summary_match = re.search(r"SV-UVM AXI Coverage:\s*([\d\.]+)%", sim_log)
    cov_pct = float(cov_summary_match.group(1)) if cov_summary_match else 0.0

    print(f"UVM Errors Detected  : {uvm_errors}")
    print(f"UVM Fatals Detected  : {uvm_fatals}")
    print(f"SVA Assertion Fails  : {sva_errors}")
    print(f"Raw Simulator Errors : {len(raw_errors)}")
    print(f"Functional Coverage  : {cov_pct:.2f}%")
    print("\nConcurrent Cover Property Status:")
    if cover_reports:
        for prop_name, status in cover_reports:
            print(f"  - {prop_name:<35}: {status}")
    else:
        print("  (No cover properties reported)")

    if uvm_errors > 0 or uvm_fatals > 0 or sva_errors > 0 or len(raw_errors) > 0:
        print("\n[FAIL] Testbench completed with errors!", file=sys.stderr)
        return 1

    print("\n[PASS] All SV-UVM tests and concurrent SVA assertions passed successfully!")
    return 0


def main():
    test_name = sys.argv[1] if len(sys.argv) > 1 else "mac_axi_test"
    rc = run_xsim_uvm(test_name)
    sys.exit(rc)


if __name__ == "__main__":
    main()
