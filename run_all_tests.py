"""
Master Test Runner for NCKH RISC-V + Secure MAC SoC Project (Plan PA 1).
Executes Linters, Parallel Cocotb Unit/SoC/Benchmark Suites, pyuvm, Hypothesis,
Verilator C++ Fault/MLP Harness, SymbiYosys Formal Proofs, and Sequential RTL Mutation Testing.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import os
import subprocess
import sys
import time
from pathlib import Path


def _run_subprocess_worker(payload: tuple[str, list[str], str, dict[str, str]]) -> tuple[str, bool, float, str]:
    """Worker invoked in ProcessPoolExecutor or sequentially; returns (name, passed, elapsed, output)."""
    name, cmd, cwd, env = payload
    start = time.time()
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.time() - start
    combined = (proc.stdout or "") + (("\n[STDERR]\n" + proc.stderr) if proc.stderr else "")
    return name, (proc.returncode == 0), elapsed, combined


def run_step_streaming(step_name: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> tuple[bool, float]:
    print("\n" + "=" * 80, flush=True)
    print(f"RUNNING STEP: {step_name}", flush=True)
    print("=" * 80, flush=True)
    start_time = time.time()
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True)
    elapsed = time.time() - start_time
    status = "PASSED" if proc.returncode == 0 else "FAILED"
    print(f"\n>>> [{status}] {step_name} (Time: {elapsed:.2f}s)\n", flush=True)
    return proc.returncode == 0, elapsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Master Parallel Verification Runner (Plan PA 1)")
    parser.add_argument("--jobs", "-j", type=int, default=4, help="Parallel worker processes for Stage B (default: 4)")
    parser.add_argument("--sim", choices=["icarus", "verilator"], default=os.environ.get("SIM", "icarus"), help="Cocotb simulator backend (default: icarus)")
    parser.add_argument("--waves", choices=["0", "1"], default=os.environ.get("WAVES", "0"), help="Enable VCD/FST wave dumps (default: 0)")
    parser.add_argument("--skip-heavy", action="store_true", help="Skip Verilator C++ 81k bench and SymbiYosys formal runs")
    args = parser.parse_args()

    root_dir = Path(__file__).resolve().parent
    py_cmd = [sys.executable]

    env = os.environ.copy()
    env["SIM"] = args.sim
    env["WAVES"] = args.waves

    stage_a_pre = [
        ("0. Runner Gate Integrity Verification (check_gate)", py_cmd + [str(root_dir / "tools" / "check_gate.py")]),
        ("1. PySlang RTL Linter & Elaboration Check", py_cmd + [str(root_dir / "tools" / "linting" / "run_full_linter.py")]),
    ]

    stage_b_parallel = [
        ("2. Cocotb ALU Top Tests & Functional Coverage (30 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "alu_top" / "run_tests.py")]),
        ("3. Cocotb Hazard Unit Tests & SVA Invariants (13 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "hazard_unit" / "run_tests.py")]),
        ("4. Cocotb CPU Core Sub-Units (Branch & Regfile)", py_cmd + [str(root_dir / "tb" / "cocotb" / "cpu_units" / "run_tests.py")]),
        ("5. RV32I ISA Compliance Suite (7 Micro-Programs)", py_cmd + [str(root_dir / "tb" / "cocotb" / "riscv_isa" / "run_tests.py")]),
        ("6. Cocotb Secure MAC Tests & Modulo-3 Coverage (10 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac" / "run_mac_tests.py")]),
        ("7. Cocotb EWMA Adaptive Anomaly & Corner Cases (8 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac" / "test_adaptive_threshold.py")]),
        ("8. Cocotb Dual-Rail Control-Path Fault Injection (5 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac" / "test_control_fault.py")]),
        ("9. Cocotb SoC System Integration Tests (4 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "top_module" / "run_top_tests.py")]),
        ("10. Traditional SystemVerilog Self-Checking Testbenches", py_cmd + [str(root_dir / "tools" / "run_sv_tb.py")]),
        ("11. Cocotb Fault Injection Campaign (4,400 Trials)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac" / "run_fault_campaign.py")]),
        ("12. Cocotb AI Inference Resilience Benchmark (INT8 FC Layer)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac" / "run_ai_resilience_test.py")]),
        ("13. Cocotb CPU-to-AXI Master Bridge Suite (6 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "cpu_axi_bridge" / "run_tests.py")]),
        ("14. Cocotb Secure MAC AXI4-Lite IP Suite (12 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac_axi" / "run_tests.py")]),
        ("15. Cocotb AXI4-Lite Crossbar Interconnect Suite (6 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "axi_interconnect" / "run_tests.py")]),
        ("16. Cocotb Full AXI-Lite SoC Integration Suite (6 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "top_module_axi" / "run_tests.py")]),
        ("17. Cocotb Digits MLP AXI Resilience Benchmark (2 Cases)", py_cmd + [str(root_dir / "tb" / "cocotb" / "secure_mac_axi" / "run_ml_inference_test.py")]),
        ("18. Independent Benchmarks (Embench-IoT & RISC-V ACT)", py_cmd + [str(root_dir / "tb" / "cocotb" / "benchmarks" / "run_benchmarks.py")]),
        ("19. Comparative MAC Architectures Suite (5 Baseline/Redundancy MACs)", py_cmd + [str(root_dir / "tb" / "cocotb" / "mac_comparison" / "run_tests.py")]),
        ("20. Redteam Regression & Defect Tracker Suite (29 Cases)", py_cmd + [str(root_dir / "tb" / "redteam" / "run_redteam.py")]),
        ("21. PyUVM Multi-Seed Secure MAC Verification Suite", py_cmd + [str(root_dir / "tb" / "uvm" / "run_uvm.py"), "--env", "mac", "--seeds", "5"]),
        ("22. IP-Level pyuvm AXI4-Lite & Security Suite (100% Coverage)", py_cmd + [str(root_dir / "tb" / "pyuvm" / "secure_mac_axi" / "run_pyuvm.py")]),
        ("23. Hypothesis Algebraic & FSM Property Tests (6 Properties)", py_cmd + ["-m", "pytest", str(root_dir / "tb" / "property_tests" / "test_mac_ewma_hypothesis.py"), "-v"]),
        ("24. Xsim SystemVerilog UVM & Concurrent SVA Suite", py_cmd + [str(root_dir / "tools" / "run_xsim_uvm.py")]),
    ]

    if not args.skip_heavy:
        stage_b_parallel.extend([
            ("25. Verilator C++ 7-MAC Fault & INT8 MLP Campaign (81,000+ Trials)", py_cmd + [str(root_dir / "tb" / "verilator_bench" / "run_verilator_bench.py")]),
            ("26. SymbiYosys Formal Proofs (BMC + Prove + Cover)", py_cmd + [str(root_dir / "formal" / "run_formal.py")]),
        ])

    stage_c_post = [
        ("27. Corner Case Verification Matrix Audit", py_cmd + [str(root_dir / "tools" / "check_corner_matrix.py")]),
        # NOTE: mutate_rtl.py temporarily modifies RTL files in place and MUST remain sequential.
        ("28. RTL Hardware Mutation Testing Campaign (22 Mutants)", py_cmd + [str(root_dir / "tools" / "mutate_rtl.py")]),
    ]

    print(f"Running Verification Regression (jobs={args.jobs}, sim={args.sim}, waves={args.waves}, skip_heavy={args.skip_heavy})")

    results: list[tuple[str, bool, float]] = []
    all_passed = True

    # Stage A: Sequential Pre-Gate
    for name, cmd in stage_a_pre:
        passed, elapsed = run_step_streaming(name, cmd, root_dir, env)
        results.append((name, passed, elapsed))
        if not passed:
            all_passed = False

    # Stage B: Parallel Pool (or sequential if jobs <= 1)
    if args.jobs <= 1:
        for name, cmd in stage_b_parallel:
            passed, elapsed = run_step_streaming(name, cmd, root_dir, env)
            results.append((name, passed, elapsed))
            if not passed:
                all_passed = False
    else:
        print("\n" + "=" * 80)
        print(f"STAGE B: RUNNING {len(stage_b_parallel)} SUITES IN PARALLEL (workers={args.jobs})")
        print("=" * 80)
        order_idx = {name: i for i, (name, _) in enumerate(stage_b_parallel)}
        parallel_results: dict[int, tuple[str, bool, float]] = {}
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            futs = {
                pool.submit(_run_subprocess_worker, (name, cmd, str(root_dir), env)): name
                for name, cmd in stage_b_parallel
            }
            for fut in as_completed(futs):
                name, passed, elapsed, out = fut.result()
                status = "PASSED" if passed else "FAILED"
                print(f">>> [{status}] {name} (Time: {elapsed:.2f}s)", flush=True)
                if not passed:
                    print(out[-4000:], flush=True)
                    all_passed = False
                parallel_results[order_idx[name]] = (name, passed, elapsed)
        for idx in sorted(parallel_results):
            results.append(parallel_results[idx])

    # Stage C: Sequential Post-Barrier (Corner Matrix + In-Place RTL Mutation)
    for name, cmd in stage_c_post:
        passed, elapsed = run_step_streaming(name, cmd, root_dir, env)
        results.append((name, passed, elapsed))
        if not passed:
            all_passed = False

    total_suites = len(results)
    print("\n" + "=" * 80)
    print("                      SUMMARY TEST DASHBOARD")
    print("=" * 80)
    print(f"{'Test Suite':<65} | {'Status':<8} | {'Time':<8}")
    print("-" * 80)
    for name, passed, elapsed in results:
        status_str = "[PASS]" if passed else "[FAIL]"
        print(f"{name:<65} | {status_str:<8} | {elapsed:>6.2f}s")
    print("=" * 80)

    try:
        from tools.generate_verification_report import generate_report
        report_path = root_dir / "reports" / "master_verification_report.md"
        generate_report(results, report_path)
    except Exception as e:
        print(f"Note: Could not generate master report: {e}")

    if all_passed:
        print(f"\n[SUCCESS] ALL {total_suites} COMPREHENSIVE VERIFICATION SUITES PASSED (100% SUCCESS)!\n")
        return 0
    print("\n[FAIL] SOME TESTS FAILED. PLEASE CHECK LOGS ABOVE.\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
