"""
Runner for RISC-V Pipeline Hazard Unit cocotb tests.
Uses cocotb_tools.runner with Icarus Verilog.
"""
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def test_hazard_unit_runner():
    """Build and run all cocotb tests for hazard_unit."""
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

    sources = [
        root_dir / "rtl" / "cpu" / "hazard_unit_sva.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit.sv",
    ]
    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        includes=[root_dir / "rtl" / "include"],
        hdl_toplevel="hazard_unit",
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="hazard_unit",
        test_module="test_hazard_unit",
        waves=True,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    test_hazard_unit_runner()
