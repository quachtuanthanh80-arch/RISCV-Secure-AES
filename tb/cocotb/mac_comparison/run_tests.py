"""
Master Cocotb 2.1 Runner for Comparative MAC Architectures.
Builds and executes functional verification on:
  1. dmr_mac    (Dual Modular Redundancy)
  2. tmr_mac    (Triple Modular Redundancy)
  3. approx_mac (Approximate Computing)
  4. reso_mac   (Time-Redundancy RESO)
"""

import sys
from pathlib import Path

test_dir = Path(__file__).resolve().parent
root_dir = test_dir.parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.cocotb.common.runner_utils import exit_on_results, clean_results_xml, IcarusTolerant


def run_comparative_mac_tests():
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent

    test_configs = [
        {
            "name": "baseline_mac",
            "sources": [root_dir / "rtl" / "mac" / "baseline_mac.v"],
            "toplevel": "baseline_mac",
            "test_module": "test_baseline_mac",
        },
        {
            "name": "dmr_mac",
            "sources": [root_dir / "rtl" / "mac" / "dmr_mac.v"],
            "toplevel": "dmr_mac",
            "test_module": "test_dmr_mac",
        },
        {
            "name": "tmr_mac",
            "sources": [root_dir / "rtl" / "mac" / "tmr_mac.v"],
            "toplevel": "tmr_mac",
            "test_module": "test_tmr_mac",
        },
        {
            "name": "approx_mac",
            "sources": [root_dir / "rtl" / "mac" / "approx_mac.v"],
            "toplevel": "approx_mac",
            "test_module": "test_approx_mac",
        },
        {
            "name": "reso_mac",
            "sources": [root_dir / "rtl" / "mac" / "reso_mac.v"],
            "toplevel": "reso_mac",
            "test_module": "test_reso_mac",
        },
    ]

    all_passed = True
    print("\n" + "="*70)
    print("  RUNNING COMPARATIVE MAC ARCHITECTURE VERIFICATION SUITE")
    print("="*70)

    for cfg in test_configs:
        print(f"\n>>> Running Verification for: {cfg['name']}...")
        sim_build = test_dir / "sim_build"
        clean_results_xml(sim_build / "results.xml")
        runner = IcarusTolerant()
        try:
            runner.build(
                sources=cfg["sources"],
                hdl_toplevel=cfg["toplevel"],
                build_dir=sim_build,
                parameters={"IN_WIDTH": 8, "OUT_WIDTH": 32},
                build_args=["-g2012"],
                waves=True,
                always=True,
            )
            results_xml = runner.test(
                hdl_toplevel=cfg["toplevel"],
                test_module=cfg["test_module"],
                build_dir=sim_build,
                waves=True,
            )
            num_tests, num_failed = exit_on_results(results_xml, min_tests=1)
        except SystemExit as e:
            if e.code != 0:
                print(f">>> [FAIL] {cfg['name']} failed gate check!", file=sys.stderr)
                all_passed = False
        except Exception as e:
            print(f">>> [FAIL] {cfg['name']} encountered failure: {e}", file=sys.stderr)
            all_passed = False

    print("\n" + "="*70)
    if all_passed:
        print("  ALL COMPARATIVE MAC ARCHITECTURES PASSED VERIFICATION (100% SUCCESS)")
    else:
        print("  SOME MAC ARCHITECTURE TESTS FAILED!")
    print("="*70 + "\n")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(run_comparative_mac_tests())
