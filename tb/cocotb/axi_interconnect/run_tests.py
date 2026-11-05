"""
Pytest and standalone runner for axi_interconnect_1m2s Cocotb tests.
Uses cocotb_tools.runner with Icarus Verilog.
"""
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def test_axi_interconnect_runner():
    """Build and run all Cocotb tests for axi_interconnect_1m2s."""
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

    sources = [
        root_dir / "rtl" / "bus" / "axi_interconnect_sva.sv",
        root_dir / "rtl" / "bus" / "axi_interconnect_1m2s.v",
    ]
    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        includes=[root_dir / "rtl" / "include"],
        hdl_toplevel="axi_interconnect_1m2s",
        build_dir=sim_build,
        parameters={"C_AXI_ADDR_WIDTH": 32, "C_AXI_DATA_WIDTH": 32},
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="axi_interconnect_1m2s",
        test_module="test_axi_interconnect",
        build_dir=sim_build,
        waves=True,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    test_axi_interconnect_runner()
