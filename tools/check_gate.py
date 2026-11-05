#!/usr/bin/env python3
"""
Gate Integrity Self-Check.
Verifies that cocotb test failures properly trigger a non-zero exit code (fixing TB-01).
Exits 0 if and only if an intentional test failure is caught and causes exit code != 0.
"""

import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE_RUNNER = ROOT / "tb" / "cocotb" / "gate_check" / "run_gate_probe.py"


def main():
    print("=" * 80)
    print("CHECKING RUNNER GATE INTEGRITY (TB-01 VERIFICATION)")
    print("=" * 80)

    proc = subprocess.run(
        [sys.executable, str(PROBE_RUNNER)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    if proc.returncode != 0:
        print(f"[PASS] Gate correctly reported non-zero exit code ({proc.returncode}) for failing test.")
        print("=" * 80)
        sys.exit(0)
    else:
        print("[FATAL ERROR] Gate integrity violation! Failing test exited with code 0!", file=sys.stderr)
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
        print("=" * 80, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
