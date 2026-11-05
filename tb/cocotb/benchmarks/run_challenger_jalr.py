"""
Runner for Challenger JAL/JALR Stress Test
"""
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant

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

sim_build = test_dir / "sim_build_challenger_jalr"
clean_results_xml(sim_build / "results.xml")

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
runner.test(
    hdl_toplevel="top_module",
    test_module="test_challenger_jal_jalr_stress",
    test_dir=test_dir,
    build_dir=sim_build,
    results_xml=str(results_xml),
    waves=False,
)
exit_on_results(results_xml, min_tests=1)
