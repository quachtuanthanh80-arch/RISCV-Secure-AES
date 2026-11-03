"""
Master Runner for Independent Reputable Benchmarks:
1. RISC-V International Architectural Certification Tests (riscv-arch-test / ACT) on RV32I top_module
2. Embench-IoT Embedded Benchmark Suite (matmult-int, crc32, prime_sieve) on AXI SoC (top_module_axi)
3. TinyML Anomaly Detection & Optical Digits Inference Benchmark on Secure MAC AXI
4. PolyBench/C GEMM (General Matrix Multiply) Scaling & EWMA Online Anomaly Tracking
"""
import os
import subprocess
import sys
from pathlib import Path
from cocotb_tools.runner import get_runner, Icarus


class IcarusTolerant(Icarus):
    """Icarus runner that tolerates SVA/unsupported warnings gracefully."""

    def _execute(self, cmds, cwd=None):
        for cmd in cmds:
            self.log.info(
                "Running command %s in directory %s",
                " ".join(f"'{c}'" if " " in str(c) else str(c) for c in cmd),
                cwd,
            )
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                env=self.env,
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout)
            if proc.stderr:
                print(proc.stderr, file=sys.stderr)

            if proc.returncode != 0:
                has_real_error = any(
                    'error:' in line.lower() and 'sorry:' not in line.lower()
                    for line in (proc.stderr or "").split('\n')
                )
                vvp_path = cwd / "sim.vvp" if cwd else None
                if has_real_error or (vvp_path and not vvp_path.exists()):
                    raise subprocess.CalledProcessError(
                        proc.returncode, cmd,
                        output=proc.stdout, stderr=proc.stderr
                    )
                else:
                    self.log.warning(
                        "iverilog returned exit code %d but only warnings found, continuing...",
                        proc.returncode
                    )


def run_riscv_act_benchmark():
    """Run RISC-V International Architectural Certification Tests (riscv-arch-test)."""
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent

    sources = [
        root_dir / "rtl" / "cpu" / "alu.sv",
        root_dir / "rtl" / "cpu" / "branch_cmp.sv",
        root_dir / "rtl" / "cpu" / "control_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit_sva.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit.sv",
        root_dir / "rtl" / "cpu" / "imem.sv",
        root_dir / "rtl" / "cpu" / "dmem.sv",
        root_dir / "rtl" / "cpu" / "instruction_decoder.sv",
        root_dir / "rtl" / "cpu" / "pipe_if_id.sv",
        root_dir / "rtl" / "cpu" / "pipe_id_ex.sv",
        root_dir / "rtl" / "cpu" / "pipe_ex_mem.sv",
        root_dir / "rtl" / "cpu" / "pipe_mem_wb.sv",
        root_dir / "rtl" / "cpu" / "regfile.sv",
        root_dir / "rtl" / "cpu" / "riscv_cpu.sv",
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "top" / "top_module.v",
    ]

    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    sim_build = test_dir / "sim_build_act"
    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = sim_build / "results.xml"
    return runner.test(
        hdl_toplevel="top_module",
        test_module="test_riscv_arch_test",
        test_dir=test_dir,
        build_dir=sim_build,
        results_xml=str(results_xml),
        waves=False,
    )


def run_embench_matmult_benchmark():
    """Run Embench-IoT Workload Suite (matmult-int, crc32, prime_sieve) on AXI SoC."""
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent

    sources = [
        root_dir / "rtl" / "cpu" / "alu.sv",
        root_dir / "rtl" / "cpu" / "branch_cmp.sv",
        root_dir / "rtl" / "cpu" / "control_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit_sva.sv",
        root_dir / "rtl" / "cpu" / "imem.sv",
        root_dir / "rtl" / "cpu" / "dmem.sv",
        root_dir / "rtl" / "cpu" / "dmem_axi.v",
        root_dir / "rtl" / "cpu" / "instruction_decoder.sv",
        root_dir / "rtl" / "cpu" / "pipe_if_id.sv",
        root_dir / "rtl" / "cpu" / "pipe_id_ex.sv",
        root_dir / "rtl" / "cpu" / "pipe_ex_mem.sv",
        root_dir / "rtl" / "cpu" / "pipe_mem_wb.sv",
        root_dir / "rtl" / "cpu" / "regfile.sv",
        root_dir / "rtl" / "cpu" / "riscv_cpu.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master_sva.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master.v",
        root_dir / "rtl" / "bus" / "axi_interconnect_sva.sv",
        root_dir / "rtl" / "bus" / "axi_interconnect_1m2s.v",
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        root_dir / "rtl" / "mac" / "secure_mac_axi.v",
        root_dir / "rtl" / "top" / "top_module_axi.v",
    ]

    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    sim_build = test_dir / "sim_build_embench"
    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module_axi",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = sim_build / "results.xml"
    return runner.test(
        hdl_toplevel="top_module_axi",
        test_module="test_embench_matmult",
        test_dir=test_dir,
        build_dir=sim_build,
        results_xml=str(results_xml),
        waves=False,
    )


def run_tinyml_benchmark():
    """Run TinyML Optical Digits MLP Inference & SEU Resilience Benchmark."""
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent

    sources = [
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        root_dir / "rtl" / "mac" / "secure_mac_axi.v",
    ]

    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    sim_build = test_dir / "sim_build_tinyml"
    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="secure_mac_axi",
        parameters={"IN_WIDTH": 8, "OUT_WIDTH": 16, "USE_ADAPTIVE_THRESHOLD": 0},
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = sim_build / "results.xml"
    return runner.test(
        hdl_toplevel="secure_mac_axi",
        test_module="test_tinyml_inference",
        test_dir=test_dir,
        build_dir=sim_build,
        results_xml=str(results_xml),
        waves=False,
    )


def run_polybench_gemm_benchmark():
    """Run PolyBench/C GEMM Scaling & EWMA Online Anomaly Detection Benchmark."""
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent

    sources = [
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        root_dir / "rtl" / "mac" / "secure_mac_axi.v",
    ]

    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    sim_build = test_dir / "sim_build_polybench"
    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="secure_mac_axi",
        parameters={"IN_WIDTH": 8, "OUT_WIDTH": 16, "USE_ADAPTIVE_THRESHOLD": 1},
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = sim_build / "results.xml"
    return runner.test(
        hdl_toplevel="secure_mac_axi",
        test_module="test_polybench_gemm",
        test_dir=test_dir,
        build_dir=sim_build,
        results_xml=str(results_xml),
        waves=False,
    )


def verify_benchmark_suite(suite_name: str, xml_path: Path, expected_count: int):
    """Verify results from a benchmark suite's results.xml."""
    import xml.etree.ElementTree as ET
    from cocotb_tools.runner import get_results

    if not xml_path or not Path(xml_path).is_file():
        print(f"ERROR: {suite_name} results file not found at {xml_path}")
        return False, 0, 1

    num_tests, num_failed = get_results(Path(xml_path))
    passed = num_tests - num_failed

    print(f"\n--- {suite_name} Results ---")
    print(f"Total: {num_tests} | Passed: {passed} | Failed: {num_failed}")

    try:
        tree = ET.parse(xml_path)
        for tc in tree.getroot().findall(".//testcase"):
            tc_name = tc.attrib.get("name", "unknown")
            fail_el = tc.find("failure")
            err_el = tc.find("error")
            status = "FAIL" if (fail_el is not None or err_el is not None) else "PASS"
            print(f"  - {tc_name}: {status}")
    except Exception as e:
        print(f"  Warning: could not parse detailed testcase names: {e}")

    if num_tests != expected_count:
        print(f"ERROR: {suite_name} expected {expected_count} tests, got {num_tests}!")
        return False, num_tests, num_failed or 1

    if num_failed > 0:
        print(f"ERROR: {suite_name} had {num_failed} failing test(s)!")
        return False, num_tests, num_failed

    return True, num_tests, 0


if __name__ == "__main__":
    print("=" * 75)
    print("RUNNING COMPLETE MASTER BENCHMARK SUITE")
    print("  1. RISC-V Architectural Certification Tests (ACT - 10 Categories)")
    print("  2. Embench-IoT Embedded Workloads (matmult-int, crc32, prime_sieve)")
    print("  3. TinyML Optical Digits MLP Inference & SEU Resilience")
    print("  4. PolyBench/C GEMM Scaling & Online EWMA Anomaly Tracking")
    print("=" * 75)

    suites = [
        ("Part 1: RISC-V Architectural Certification Tests (ACT)", run_riscv_act_benchmark, 10),
        ("Part 2: Embench-IoT Embedded Workload Suite", run_embench_matmult_benchmark, 5),
        ("Part 3: TinyML Optical Digits Inference & Resilience Benchmark", run_tinyml_benchmark, 2),
        ("Part 4: PolyBench/C GEMM Scaling & EWMA Anomaly Tracking", run_polybench_gemm_benchmark, 2),
    ]

    total_tests = 0
    total_passed = 0
    total_failed = 0
    suite_errors = []

    for name, run_func, expected in suites:
        print(f"\n[RUNNING] {name}...")
        try:
            res_xml = run_func()
            ok, n_tests, n_failed = verify_benchmark_suite(name, res_xml, expected)
            total_tests += n_tests
            total_failed += n_failed
            total_passed += (n_tests - n_failed)
            if not ok or n_failed > 0:
                suite_errors.append(f"{name}: {n_failed} failures out of {n_tests} tests")
        except Exception as e:
            print(f"EXCEPTION while running {name}: {e}")
            suite_errors.append(f"{name}: Exception {e}")
            total_failed += 1

    print("\n" + "=" * 75)
    print(f"BENCHMARK EXECUTION SUMMARY")
    print(f"Total Tests Executed : {total_tests} (Expected: 19)")
    print(f"Total Tests Passed   : {total_passed}")
    print(f"Total Tests Failed   : {total_failed}")
    print("=" * 75)

    if suite_errors or total_failed > 0 or total_tests != 19 or total_passed != 19:
        print("\n" + "!" * 75)
        print("ERROR: BENCHMARK SUITE DID NOT PASS 100% CLEANLY!")
        for err in suite_errors:
            print(f"  - {err}")
        print("!" * 75)
        sys.exit(1)

    print("\n" + "=" * 75)
    print("ALL 4 BENCHMARK SUITES COMPLETED AND PASSED 100% CLEANLY!")
    print(f"Total Tests: {total_tests} | Passed: {total_passed} | Failed: 0 | Skipped: 0")
    print("=" * 75)
    sys.exit(0)
