"""
Master Test Runner for riscv-secure-aes.
Runs the Phase 3 gates (firmware build + Verilator Gate 1/2/2B/3, through WSL on Windows), the CPU/bus cocotb suites,
SymbiYosys formal (unless --skip-heavy) and the corner-case matrix audit.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import os
import subprocess
import sys
import time
from pathlib import Path, PurePath


def gates_command(root: PurePath, platform: str) -> list[str]:
    """The Verilator gates need a Linux shell: WSL on Windows, the current shell elsewhere."""
    script = root / "tools" / "gates" / "run_phase3_gates.sh"
    if platform != "win32":
        return ["bash", str(script), "all"]
    linux_path = f"/mnt/{script.drive[0].lower()}{script.as_posix()[2:]}"
    return ["wsl", "-d", "Ubuntu", "--", "bash", linux_path, "all"]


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
    parser.add_argument("--skip-heavy", action="store_true", help="Skip SymbiYosys formal runs")
    args = parser.parse_args()

    root_dir = Path(__file__).resolve().parent
    py_cmd = [sys.executable]

    env = os.environ.copy()
    env["SIM"] = args.sim
    env["WAVES"] = args.waves

    stage_a_pre = [
        ("0. Runner Gate Integrity Verification (check_gate)", py_cmd + [str(root_dir / "tools" / "check_gate.py")]),
        ("1a. PySlang RTL Linter & Elaboration Check", py_cmd + [str(root_dir / "tools" / "linting" / "run_full_linter.py")]),
        ("0b. Unit tests of the tools", py_cmd + ["-m", "pytest", "-q", str(root_dir / "tools")]),
        ("0c. Corner-case matrix consistency", py_cmd + [str(root_dir / "tools" / "check_corner_matrix.py")]),
        ("1. Gate 2B firmware build + size/ISA audit (RV32I -O2)", py_cmd + [str(root_dir / "sw" / "build_bench.py")]),
        ("2. Gate 1/2/2B/3 Verilator lint, FIPS-197 golden, firmware bench, AXI negative", gates_command(root_dir, sys.platform)),
    ]
    guards = root_dir / "tools" / "guards" / "run_guards.py"
    if guards.exists():  # process guards are not part of the public source tree
        stage_a_pre.insert(0, ("00. Process guards (facts, handoff, header, protected, commitmsg)", py_cmd + [str(guards)]))

    stage_b_parallel = [
        ("3. Cocotb Hazard Unit Tests & SVA Invariants", py_cmd + [str(root_dir / "tb" / "cocotb" / "hazard_unit" / "run_tests.py")]),
        ("4. Cocotb CPU Core Sub-Units (Branch & Regfile)", py_cmd + [str(root_dir / "tb" / "cocotb" / "cpu_units" / "run_tests.py")]),
        ("4b. RV32I ISA Micro-Program Suite on top_module_axi", py_cmd + [str(root_dir / "tb" / "cocotb" / "riscv_isa" / "run_tests.py")]),
        ("5. Cocotb CPU-to-AXI Master Bridge Suite", py_cmd + [str(root_dir / "tb" / "cocotb" / "cpu_axi_bridge" / "run_tests.py")]),
        ("6. Cocotb AXI4-Lite Crossbar Interconnect Suite", py_cmd + [str(root_dir / "tb" / "cocotb" / "axi_interconnect" / "run_tests.py")]),
        ("6b. Cocotb SoC Integration: CPU drives dmem_axi + aes256_axi (FIPS-197 C.3, SW_ZEROIZE)", py_cmd + [str(root_dir / "tb" / "cocotb" / "top_module_axi" / "run_tests.py")]),
        ("6d. CPU/bus/reset end-to-end tests on top_module_axi (e2e, RV32I ACT-style, x0, branch timing, parity trap)", py_cmd + [str(root_dir / "tb" / "e2e" / "run_e2e_tests.py")]),
        ("6c. CPU Redteam: ISS fuzz LAT 0/1/3 + open findings vs known_failing.txt", py_cmd + [str(root_dir / "tb" / "redteam" / "run_redteam.py")]),
    ]

    if not args.skip_heavy:
        stage_b_parallel.extend([
            ("7. SymbiYosys Formal Proofs (BMC + Prove + Cover)", py_cmd + [str(root_dir / "formal" / "run_formal.py")]),
        ])

    stage_c_post = []
    if not args.skip_heavy:
        # Sequential on purpose: the hazard-unit mutants rebuild the same redteam CPU simulator as step 6c.
        stage_c_post.append(
            ("9. RTL Mutation Campaign (hazard, ALU, AES via Gate 2/3, bridge; kill rate >= 90%)", py_cmd + [str(root_dir / "tools" / "mutate_rtl.py")]),
        )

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

    # Stage C: sequential post-barrier steps (RTL mutation campaign)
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

    if all_passed:
        known = (root_dir / "tb" / "redteam" / "known_failing.txt").read_text(encoding="utf-8").splitlines()
        still_open = sum(bool(line.strip()) and not line.lstrip().startswith("#") for line in known)
        print(f"\n[SUCCESS] ALL {total_suites} SUITES PASSED; {still_open} KNOWN CPU FINDINGS STILL FAIL (tb/redteam/known_failing.txt)\n")
        return 0
    print("\n[FAIL] SOME TESTS FAILED. PLEASE CHECK LOGS ABOVE.\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
