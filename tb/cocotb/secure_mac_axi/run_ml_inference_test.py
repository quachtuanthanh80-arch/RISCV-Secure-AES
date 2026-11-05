"""
run_ml_inference_test.py
=============================================================================
Pytest and standalone runner for Cocotb Machine Learning Resilience Benchmark
on secure_mac_axi (AXI4-Lite IP).
Uses cocotb_tools.runner with Icarus Verilog.
=============================================================================
"""

import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def test_ml_inference_resilience_runner():
    """Build and run the full-model ML resilience benchmark for secure_mac_axi."""
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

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

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="secure_mac_axi",
        build_dir=sim_build,
        parameters={"IN_WIDTH": 8, "OUT_WIDTH": 16},
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="secure_mac_axi",
        test_module="test_ml_inference_fault",
        build_dir=sim_build,
        waves=False,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    test_ml_inference_resilience_runner()
