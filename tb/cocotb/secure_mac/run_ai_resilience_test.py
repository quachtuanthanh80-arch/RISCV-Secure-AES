import os
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def run_ai_resilience():
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

    sources = [
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
    ]
    for src in sources:
        assert src.exists(), f"Source not found: {src}"

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="secure_mac",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="secure_mac",
        test_module="test_ai_inference_resilience",
        build_dir=sim_build,
        waves=False,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    run_ai_resilience()
