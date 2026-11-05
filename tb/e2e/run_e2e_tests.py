"""
run_e2e_tests.py
=============================================================================
Master Test Runner for Fault-Tolerant RISC-V Neural SoC E2E Test Suite.
Executes all 4 Tiers of requirement-driven opaque-box verification:
  - Tier 1: Feature Coverage (50 test cases across 10 features)
  - Tier 2: Boundary & Corner Cases (50 test cases)
  - Tier 3: Pairwise Cross-Feature Interactions (15 test cases)
  - Tier 4: Real-World Application Workloads (8 test cases)
Total Test Suite: 123 Comprehensive Test Cases.

Generates:
  - Standard JUnit XML report: tb/e2e/junit_e2e_report.xml
  - Executive Pass/Fail Console Summary Dashboard
=============================================================================
"""

import os
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Tuple

# Ensure root directory is on PYTHONPATH
root_dir = Path(__file__).resolve().parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.e2e.harness.soc_e2e_harness import IcarusTolerant, get_soc_axi_sources


# Test Suite Definitions: (Tier Name, Module Name, Directory Relative to root)
TEST_SUITES = [
    # Tier 1: Feature Coverage (10 Features x 5 Test Cases = 50 Tests)
    ("Tier 1: Feature 1 (CPU Core)", "test_t1_cpu_core", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 2 (Memory Bus)", "test_t1_memory_bus", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 3 (MAC CED)", "test_t1_mac_ced", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 4 (Reset Glitch)", "test_t1_security_glitch", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 5 (Regfile Parity)", "test_t1_regfile_parity", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 6 (Side-Channel)", "test_t1_side_channel", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 7 (AI Inference)", "test_t1_ai_inference", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 8 (MBU Recovery)", "test_t1_mbu_recovery", root_dir / "tb" / "e2e" / "tier1_features"),
    ("Tier 1: Feature 9 (Benchmarks)", "test_t1_benchmarks", root_dir / "tb" / "e2e" / "tier1_features"),
    # Feature 10 (FPGA Metrics) removed under TB-04 (5 tautology tests deleted, to be replaced with real Vivado PPA tests in T63)

    # Tier 2: Boundary & Corner Cases (50 Tests)
    ("Tier 2: Operand Extremes (20 Cases)", "test_t2_operand_extremes", root_dir / "tb" / "e2e" / "tier2_boundaries"),
    ("Tier 2: Burst Faults (15 Cases)", "test_t2_burst_faults", root_dir / "tb" / "e2e" / "tier2_boundaries"),
    ("Tier 2: Corner Hazards (15 Cases)", "test_t2_corner_hazards", root_dir / "tb" / "e2e" / "tier2_boundaries"),

    # Tier 3: Pairwise Cross-Feature Interactions (15 Tests)
    ("Tier 3: Pairwise Cross Interactions (15 Cases)", "test_t3_cross_interactions", root_dir / "tb" / "e2e" / "tier3_pairwise"),

    # Tier 4: Real-World Application Workloads (8 Tests)
    ("Tier 4: Embench-IoT Workload (3 Cases)", "test_t4_embench_workload", root_dir / "tb" / "e2e" / "tier4_workloads"),
    ("Tier 4: TinyML Digits MLP (3 Cases)", "test_t4_tinyml_mnist", root_dir / "tb" / "e2e" / "tier4_workloads"),
    ("Tier 4: TVLA & RISC-V ACT (2 Cases)", "test_t4_tvla_and_act", root_dir / "tb" / "e2e" / "tier4_workloads"),
]


class TestCaseResult:
    def __init__(self, classname: str, name: str, sim_time: float, real_time: float, status: str, failure_msg: str = ""):
        self.classname = classname
        self.name = name
        self.sim_time = sim_time
        self.real_time = real_time
        self.status = status
        self.failure_msg = failure_msg


def parse_cocotb_results_xml(xml_path: Path, suite_module: str) -> List[TestCaseResult]:
    """Parse testcases from Cocotb's generated results.xml."""
    results = []
    if not xml_path.exists():
        return results

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for tc in root.iter("testcase"):
            name = tc.attrib.get("name", "unknown")
            classname = tc.attrib.get("classname", suite_module)
            real_time = float(tc.attrib.get("time", 0.0))
            sim_time_val = tc.attrib.get("sim_time_ns")
            if sim_time_val is None:
                prop = tc.find(".//property[@name='sim_time_duration']")
                if prop is None:
                    prop = tc.find(".//property[@name='sim_time_ns']")
                if prop is not None:
                    sim_time_val = prop.attrib.get("value", 0.0)
                else:
                    sim_time_val = 0.0
            sim_time = float(sim_time_val)

            failure = tc.find("failure")
            error = tc.find("error")
            skipped = tc.find("skipped")
            if failure is not None:
                status = "FAIL"
                failure_msg = failure.attrib.get("message", "Test failed")
            elif error is not None:
                status = "ERROR"
                failure_msg = error.attrib.get("message", "Simulation error")
            elif skipped is not None:
                status = "SKIP"
                failure_msg = skipped.attrib.get("message", "Test skipped")
            else:
                status = "PASS"
                failure_msg = ""
            results.append(TestCaseResult(classname, name, sim_time, real_time, status, failure_msg))
    except Exception as e:
        print(f"Warning: Failed to parse {xml_path}: {e}")
    return results


def generate_consolidated_junit_xml(all_results: List[TestCaseResult], output_path: Path, total_duration: float):
    """Generate consolidated standard JUnit XML report."""
    total_tests = len(all_results)
    total_failures = sum(1 for r in all_results if r.status in ("FAIL", "ERROR"))
    total_errors = sum(1 for r in all_results if r.status == "ERROR")

    root = ET.Element("testsuites", {
        "name": "E2E_Test_Suite",
        "tests": str(total_tests),
        "failures": str(total_failures),
        "errors": str(total_errors),
        "time": f"{total_duration:.3f}",
    })

    # Group by classname
    suites: Dict[str, List[TestCaseResult]] = {}
    for r in all_results:
        suites.setdefault(r.classname, []).append(r)

    for classname, tests in suites.items():
        suite_time = sum(t.real_time for t in tests)
        suite_failures = sum(1 for t in tests if t.status in ("FAIL", "ERROR"))
        ts = ET.SubElement(root, "testsuite", {
            "name": classname,
            "tests": str(len(tests)),
            "failures": str(suite_failures),
            "errors": "0",
            "time": f"{suite_time:.3f}",
        })
        for t in tests:
            tc = ET.SubElement(ts, "testcase", {
                "classname": t.classname,
                "name": t.name,
                "time": f"{t.real_time:.3f}",
                "sim_time_ns": f"{t.sim_time:.2f}",
            })
            if t.status in ("FAIL", "ERROR"):
                fail = ET.SubElement(tc, "failure", {
                    "message": t.failure_msg,
                    "type": "AssertionError",
                })
                fail.text = t.failure_msg

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ", level=0)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(output_path), encoding="utf-8", xml_declaration=True)
    print(f"\n[JUnit XML] Consolidated report generated at: {output_path}")


def main():
    print("=" * 80)
    print("      FAULT-TOLERANT RISC-V NEURAL SOC: MASTER E2E TEST RUNNER")
    print("          Opaque-Box Requirement-Driven 4-Tier Test Suite")
    print("=" * 80)

    start_total_time = time.time()
    sim_build = root_dir / "tb" / "e2e" / "sim_build_e2e"
    sim_build.mkdir(parents=True, exist_ok=True)

    sources = get_soc_axi_sources(root_dir)
    runner = IcarusTolerant()

    # Step 1: Pre-compile HDL toplevel once
    print("\n[PHASE 1] Building top_module_axi Hardware Elaboration...")
    t0 = time.time()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module_axi",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=False, # Reuse existing compilation if unchanged
    )
    build_time = time.time() - t0
    print(f"[PHASE 1] Hardware build completed cleanly in {build_time:.2f}s.\n")

    # Step 2: Execute each test module sequentially
    print("=" * 80)
    print("[PHASE 2] Executing E2E Verification Suites (Tiers 1-4)...")
    print("=" * 80)

    all_case_results: List[TestCaseResult] = []
    suite_summaries: List[Tuple[str, str, int, int, float]] = []

    for suite_desc, module_name, test_dir in TEST_SUITES:
        print(f"\n>>> Running Suite: {suite_desc} [{module_name}]")
        t_suite_start = time.time()
        for p in [test_dir / "results.xml", sim_build / "results.xml"]:
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

        try:
            runner.test(
                hdl_toplevel="top_module_axi",
                test_module=module_name,
                test_dir=test_dir,
                build_dir=sim_build,
                waves=False,
            )
            suite_passed = True
        except Exception as e:
            print(f"Suite Exception: {e}")
            suite_passed = False

        suite_duration = time.time() - t_suite_start
        xml_result_path = test_dir / "results.xml"
        if not xml_result_path.exists():
            xml_result_path = sim_build / "results.xml"
        suite_cases = parse_cocotb_results_xml(xml_result_path, module_name)

        if len(suite_cases) == 0:
            pass_count = 0
            fail_count = 1
            suite_passed = False
            status_str = "FAILED (NO RESULTS FOUND)"
        else:
            pass_count = sum(1 for c in suite_cases if c.status == "PASS")
            fail_count = sum(1 for c in suite_cases if c.status != "PASS")
            status_str = "PASSED" if (suite_passed and fail_count == 0) else "FAILED"

        all_case_results.extend(suite_cases)
        print(f">>> [{status_str}] {suite_desc}: {pass_count} passed, {fail_count} failed in {suite_duration:.2f}s")
        suite_summaries.append((suite_desc, module_name, pass_count, fail_count, suite_duration))

    total_duration = time.time() - start_total_time

    # Step 3: Generate Consolidated JUnit XML
    junit_path = root_dir / "tb" / "e2e" / "junit_e2e_report.xml"
    generate_consolidated_junit_xml(all_case_results, junit_path, total_duration)

    # Step 4: Display Final Dashboard
    print("\n" + "=" * 80)
    print("                   E2E TEST EXECUTION SUMMARY DASHBOARD")
    print("=" * 80)
    print(f"{'Test Suite / Area':<45} {'Cases':<8} {'Pass':<6} {'Fail':<6} {'Time (s)':<8}")
    print("-" * 80)

    total_pass = 0
    total_fail = 0

    for desc, mod, p, f, dur in suite_summaries:
        total = p + f
        total_pass += p
        total_fail += f
        print(f"{desc:<45} {total:<8} {p:<6} {f:<6} {dur:<8.2f}")

    print("=" * 80)
    print(f"{'TOTAL E2E VERIFICATION SUITE':<45} {total_pass + total_fail:<8} {total_pass:<6} {total_fail:<6} {total_duration:<8.2f}")
    print("=" * 80)

    # Breakdown by Tiers
    tier1_pass = sum(p for desc, _, p, _, _ in suite_summaries if desc.startswith("Tier 1"))
    tier1_total = sum(p + f for desc, _, p, f, _ in suite_summaries if desc.startswith("Tier 1"))

    tier2_pass = sum(p for desc, _, p, _, _ in suite_summaries if desc.startswith("Tier 2"))
    tier2_total = sum(p + f for desc, _, p, f, _ in suite_summaries if desc.startswith("Tier 2"))

    tier3_pass = sum(p for desc, _, p, _, _ in suite_summaries if desc.startswith("Tier 3"))
    tier3_total = sum(p + f for desc, _, p, f, _ in suite_summaries if desc.startswith("Tier 3"))

    tier4_pass = sum(p for desc, _, p, _, _ in suite_summaries if desc.startswith("Tier 4"))
    tier4_total = sum(p + f for desc, _, p, f, _ in suite_summaries if desc.startswith("Tier 4"))

    print("\n--- TIER BREAKDOWN ---")
    print(f"• Tier 1 (Feature Coverage):            {tier1_pass} / {tier1_total} PASSED ({tier1_pass/max(1, tier1_total)*100:.1f}%)")
    print(f"• Tier 2 (Boundary & Corner Cases):     {tier2_pass} / {tier2_total} PASSED ({tier2_pass/max(1, tier2_total)*100:.1f}%)")
    print(f"• Tier 3 (Cross-Feature Pairwise):      {tier3_pass} / {tier3_total} PASSED ({tier3_pass/max(1, tier3_total)*100:.1f}%)")
    print(f"• Tier 4 (Real-World Workloads):        {tier4_pass} / {tier4_total} PASSED ({tier4_pass/max(1, tier4_total)*100:.1f}%)")
    print(f"• TOTAL COMPREHENSIVE TESTS:            {total_pass} / {total_pass + total_fail} PASSED ({total_pass/max(1, total_pass + total_fail)*100:.1f}%)")

    all_suites_ok = all(f == 0 and p > 0 for _, _, p, f, _ in suite_summaries)
    if total_fail == 0 and total_pass > 0 and all_suites_ok:
        print("\n>>> [OVERALL STATUS: 100% PASSED] ALL E2E REQUIREMENTS FULLY VERIFIED! <<<\n")
        sys.exit(0)
    else:
        print(f"\n>>> [OVERALL STATUS: FAILED] {total_fail} test failures detected! <<<\n")
        sys.exit(1)



if __name__ == "__main__":
    main()
