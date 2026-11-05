"""
Pytest runner for alu_top cocotb tests.
Uses cocotb_tools.runner (Cocotb 2.0) with Icarus Verilog.
Handles iverilog SystemVerilog warnings gracefully.
"""
import os
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def test_alu_top_runner():
    """Build and run all cocotb tests for alu_top."""
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")
    
    sources = [
        root_dir / "rtl" / "cpu" / "alu.sv",
        root_dir / "rtl" / "cpu" / "control_unit.sv",
        root_dir / "rtl" / "top" / "alu_top.sv",
    ]
    
    for src in sources:
        assert src.exists(), f"Source file not found: {src}"
    
    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="alu_top",
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="alu_top",
        test_module="test_alu_top",
        waves=True,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    test_alu_top_runner()
