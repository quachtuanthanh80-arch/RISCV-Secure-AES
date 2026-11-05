import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent

if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant

def run_probe():
    sim_build = test_dir / "sim_build"
    clean_results_xml(sim_build / "results.xml")

    runner = IcarusTolerant()
    runner.build(
        sources=[test_dir / "gate_probe.v"],
        hdl_toplevel="gate_probe",
        build_dir=sim_build,
        waves=False,
        always=True,
    )
    results_xml = runner.test(
        hdl_toplevel="gate_probe",
        test_module="test_gate_probe",
        test_dir=test_dir,
        build_dir=sim_build,
        waves=False,
    )
    exit_on_results(results_xml, min_tests=1)

if __name__ == "__main__":
    run_probe()
