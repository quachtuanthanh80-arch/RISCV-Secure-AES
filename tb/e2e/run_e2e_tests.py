# run_e2e_tests.py
# Builds top_module_axi once and runs the CPU, bus and reset end-to-end cocotb modules on it.

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cocotb_tools.runner import get_results  # noqa: E402
from tb.cocotb.common.runner_utils import IcarusTolerant, clean_results_xml  # noqa: E402
from tb.e2e.harness.soc_e2e_harness import get_soc_axi_sources  # noqa: E402

E2E = ROOT / "tb" / "e2e"
BENCH = ROOT / "tb" / "cocotb" / "benchmarks"
SUITES = [
    (E2E / "tier1_features", "test_t1_cpu_core"),
    (E2E / "tier1_features", "test_t1_memory_bus"),
    (E2E / "tier1_features", "test_t1_security_glitch"),
    (E2E / "tier1_features", "test_t1_regfile_parity"),
    (E2E / "tier2_boundaries", "test_t2_operand_extremes"),
    (E2E / "tier2_boundaries", "test_t2_corner_hazards"),
    (E2E / "tier2_boundaries", "test_t2_isa_hazard_corners"),
    (E2E / "tier3_pairwise", "test_t3_aes_cpu_interactions"),
    (E2E / "tier5_adversarial", "test_t5_reset_glitch"),
    (E2E / "tier5_adversarial", "test_t5_reset_during_bus"),
    (BENCH, "test_riscv_arch_test"),
    (BENCH, "test_adversarial_m4_stress"),
    (BENCH, "test_challenger_csr_hazard"),
    (BENCH, "test_challenger_jal_jalr_stress"),
    (BENCH, "test_challenger_parity_trap"),
]
NO_CHECKERS = {"test_t5_reset_during_bus"}


def main() -> int:
    build_dir = ROOT / "sim_build" / "e2e"
    runners = {}
    for bare in (False, True):
        runners[bare] = IcarusTolerant()
        runners[bare].build(sources=get_soc_axi_sources(ROOT), hdl_toplevel="top_module_axi",
                            build_dir=build_dir / "bare" if bare else build_dir,
                            build_args=["-g2012"] + ["-DSYNTHESIS"] * bare, always=True)
    failed = 0
    summary = []
    for test_dir, module in SUITES:
        sys.path.insert(0, str(test_dir))
        results = build_dir / f"{module}.xml"
        clean_results_xml(results)
        try:
            bare = module in NO_CHECKERS
            runners[bare].test(hdl_toplevel="top_module_axi", test_module=module,
                               build_dir=build_dir / "bare" if bare else build_dir, results_xml=str(results))
        except (SystemExit, RuntimeError) as exc:
            print(f"{module}: {exc}")
        tests, fails = get_results(results) if results.is_file() else (0, 1)
        failed += fails or not tests
        summary.append(f"{module}: tests={tests} fails={fails}")
    print("\n".join(summary))
    print(f"E2E_{'FAIL' if failed else 'PASS'} suites={len(SUITES)} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
