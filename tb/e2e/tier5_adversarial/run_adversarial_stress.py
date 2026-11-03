"""
run_adversarial_stress.py
=============================================================================
Master Runner for Tier 5 Hardware Fault Injection Adversarial Stress Campaign
Executes empirical verification against F16, F17, and F18 defense mechanisms.
=============================================================================
"""

import sys
import time
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from tb.e2e.harness.soc_e2e_harness import IcarusTolerant, get_soc_axi_sources


def main():
    print("=" * 80)
    print("  TIER 5 ADVERSARIAL HARDWARE FAULT INJECTION STRESS CAMPAIGN")
    print("  Empirical Verification of F16 (Glitch), F17 (Parity), F18 (Shadow Acc)")
    print("=" * 80)

    sim_build = root_dir / "tb" / "e2e" / "sim_build_adversarial"
    sim_build.mkdir(parents=True, exist_ok=True)

    sources = get_soc_axi_sources(root_dir)
    runner = IcarusTolerant()

    print("\n[PHASE 1] Elaborating top_module_axi with Full Defense Mechanisms...")
    t0 = time.time()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module_axi",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=True,
    )
    print(f"[PHASE 1] Elaboration complete in {time.time() - t0:.2f}s.\n")

    print("[PHASE 2] Executing Adversarial Stress Suite (test_m2_fault_stress)...")
    test_dir = root_dir / "tb" / "e2e" / "tier5_adversarial"
    for p in [test_dir / "results.xml", sim_build / "results.xml"]:
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass

    runner.test(
        hdl_toplevel="top_module_axi",
        test_module="test_m2_fault_stress",
        test_dir=test_dir,
        build_dir=sim_build,
        waves=False,
    )
    print("\n[PHASE 2] Adversarial Stress Campaign Completed Successfully!")


if __name__ == "__main__":
    main()
