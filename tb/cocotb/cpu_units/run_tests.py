"""
Test runner for CPU Core sub-units (branch_cmp and regfile).
"""
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def run_all_cpu_unit_tests():
    sim_build = test_dir / "sim_build"

    # 1. Run branch_cmp tests
    print("\n--- Running branch_cmp unit tests ---")
    clean_results_xml(sim_build / "results.xml")
    sources_bc = [root_dir / "rtl" / "cpu" / "branch_cmp.sv"]
    runner_bc = IcarusTolerant()
    runner_bc.build(
        sources=sources_bc,
        hdl_toplevel="branch_cmp",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    res_bc = runner_bc.test(
        hdl_toplevel="branch_cmp",
        test_module="test_branch_cmp",
        build_dir=sim_build,
        waves=True,
    )
    exit_on_results(res_bc, min_tests=1)

    # 2. Run regfile tests
    print("\n--- Running regfile unit tests ---")
    clean_results_xml(sim_build / "results.xml")
    sources_rf = [root_dir / "rtl" / "cpu" / "regfile.sv"]
    runner_rf = IcarusTolerant()
    runner_rf.build(
        sources=sources_rf,
        hdl_toplevel="regfile",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    res_rf = runner_rf.test(
        hdl_toplevel="regfile",
        test_module="test_regfile",
        build_dir=sim_build,
        waves=True,
    )
    exit_on_results(res_rf, min_tests=1)


if __name__ == "__main__":
    run_all_cpu_unit_tests()
