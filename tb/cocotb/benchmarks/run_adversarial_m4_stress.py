"""
Runner script for Adversarial Empirical M4 Verification.
Agent: challenger_m4_act_stress
"""
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def main():
    sim_build = test_dir / "sim_build_act"
    clean_results_xml(sim_build / "results.xml")

    sources = [
        root_dir / "rtl" / "security" / "rst_glitch_filter.sv",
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

    print("===========================================================================")
    print("RUNNING ADVERSARIAL EMPIRICAL STRESS TESTS (CHALLENGER M4)")
    print("===========================================================================")

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=False,
    )
    results_xml = runner.test(
        hdl_toplevel="top_module",
        test_module="test_adversarial_m4_stress",
        test_dir=test_dir,
        build_dir=sim_build,
        waves=False,
    )
    exit_on_results(results_xml, min_tests=1)
    print("\n[CHALLENGER] All adversarial stress tests completed successfully!")


if __name__ == "__main__":
    main()
