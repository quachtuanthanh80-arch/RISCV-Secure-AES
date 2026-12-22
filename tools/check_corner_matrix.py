#!/usr/bin/env python3
# check_corner_matrix.py
# Validates tb/corner_cases/matrix.yaml: every mapped test file exists, and stated gaps are counted as partial.

import argparse
import sys
from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_known_failing(kf_path: Path) -> set:
    if not kf_path.exists():
        return set()
    lines = kf_path.read_text(encoding="utf-8").splitlines()
    failing = set()
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            failing.add(line)
    return failing


def check_corner_matrix(strict: bool = False) -> int:
    matrix_file = REPO_ROOT / "tb" / "corner_cases" / "matrix.yaml"
    known_failing_file = REPO_ROOT / "tb" / "redteam" / "known_failing.txt"

    if not matrix_file.exists():
        print(f"[FAIL] Matrix file not found: {matrix_file}", file=sys.stderr)
        return 1

    try:
        with open(matrix_file, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception as e:
        print(f"[FAIL] Error parsing YAML matrix: {e}", file=sys.stderr)
        return 1

    cases = data.get("corner_cases", [])
    if not cases:
        print("[FAIL] No corner cases defined in matrix.yaml!", file=sys.stderr)
        return 1

    known_failing = load_known_failing(known_failing_file)

    print("=" * 80)
    print("           CORNER CASE VERIFICATION MATRIX AUDIT REPORT (T08)")
    print("=" * 80)
    print(f"Total Corner Cases Defined : {len(cases)}")
    print(f"Active Known Failing Cases : {len(known_failing)}")
    print(f"Mode                       : {'STRICT (T70 Gate Target)' if strict else 'BASELINE (T08 Measurement)'}")
    print("-" * 80)

    covered = []
    partial = []
    uncovered = []
    missing_test_files = []

    for c in cases:
        cid = c.get("id")
        block = c.get("block", "unknown")
        desc = c.get("description", "")
        test_path_str = c.get("test", "").strip()
        coverpoint = c.get("coverpoint", "").strip()

        # Check if test path is defined and exists
        if test_path_str:
            test_path = REPO_ROOT / test_path_str
            if not test_path.exists():
                missing_test_files.append((cid, test_path_str))
                uncovered.append((cid, block, desc, f"File missing: {test_path_str}"))
            elif c.get("gap"):
                partial.append((cid, block, test_path_str, c["gap"]))
            else:
                covered.append((cid, block, desc, test_path_str, coverpoint))
        else:
            uncovered.append((cid, block, desc, "No test assigned yet (Pending remediation)"))

    print("\n" + "=" * 80)
    print("COVERED / MAPPED CORNER CASES:")
    print("=" * 80)
    print(f"{'ID':<12} | {'Block':<10} | {'Test Path':<40} | {'Coverpoint':<25}")
    print("-" * 80)
    for cid, blk, desc, tpath, cp in covered:
        print(f"{cid:<12} | {blk:<10} | {tpath:<40} | {cp:<25}")

    print("\n" + "=" * 80)
    print(f"PARTIALLY COVERED CORNER CASES ({len(partial)}):")
    print("=" * 80)
    for cid, blk, tpath, gap in partial:
        print(f"{cid:<12} | {blk:<10} | {tpath} | gap: {gap}")

    print("\n" + "=" * 80)
    print(f"UNCOVERED CORNER CASES ({len(uncovered)} remaining):")
    print("=" * 80)
    print(f"{'ID':<12} | {'Block':<10} | {'Status / Reason':<55}")
    print("-" * 80)
    for cid, blk, desc, reason in uncovered:
        print(f"{cid:<12} | {blk:<10} | {reason:<55}")

    print("\n" + "=" * 80)
    print("SUMMARY METRICS:")
    print("=" * 80)
    cov_pct = (len(covered) / len(cases)) * 100.0 if cases else 0.0
    print(f"Total Defined Cases : {len(cases)}")
    print(f"Covered Cases       : {len(covered)} ({cov_pct:.1f}%)")
    print(f"Partial Cases       : {len(partial)} ({len(partial) / len(cases) * 100.0:.1f}%)")
    print(f"Uncovered Cases     : {len(uncovered)} ({len(uncovered) / len(cases) * 100.0:.1f}%)")
    print(f"Missing Test Files  : {len(missing_test_files)}")

    if missing_test_files:
        print("\n[ERROR] The following corner cases reference non-existent test files:", file=sys.stderr)
        for cid, tpath in missing_test_files:
            print(f"  - {cid}: {tpath}", file=sys.stderr)
        return 1

    if strict and (uncovered or partial):
        print(f"\n[FAIL] Strict Mode Gate: {len(uncovered)} uncovered and {len(partial)} partial corner cases remain!", file=sys.stderr)
        return 1

    print("\n[PASS] Corner case matrix is valid and verified against test suite baseline!")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Check Corner Case Verification Matrix")
    parser.add_argument("--strict", action="store_true", help="Enforce 100%% coverage (T70 requirement)")
    args = parser.parse_args()

    rc = check_corner_matrix(strict=args.strict)
    sys.exit(rc)


if __name__ == "__main__":
    main()
