"""
Runner for RV32I ISA Compliance cocotb tests.
Uses cocotb_tools.runner with Icarus Verilog on top_module_axi (sim.f).
"""
import os
import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent  # D:/NCKH
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def run_riscv_isa_tests():
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

    # Full AXI SoC from the simulation filelist (CPU + AXI bus + dmem_axi + aes256_axi + SVA checkers)
    sources = [
        root_dir / line.strip()
        for line in (root_dir / "rtl" / "filelists" / "sim.f").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith(("//", "#"))
    ]

    for src in sources:
        assert src.exists(), f"Source file not found: {src}"

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module_axi",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=True,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="top_module_axi",
        test_module="test_riscv_isa",
        build_dir=sim_build,
        waves=True,
    )
    exit_on_results(results_xml, min_tests=1)


if __name__ == "__main__":
    run_riscv_isa_tests()
