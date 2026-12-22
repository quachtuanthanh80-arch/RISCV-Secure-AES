#!/usr/bin/env python3
# test_third_party_fi_report.py
# Unit tests for the H4 decision rules on hand-computed counts.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import third_party_fi_report as report  # noqa: E402


def cell(cfg, mode, covered, now, fixed, workload=0):
    base = {"cfg": cfg, "workload": workload, "mode": mode, "register": "r", "bits": 1, "gate5_target": 0, "phase": "read", "block": "detected"}
    return [base | {"sw_now": "detected", "sw_fixed": "detected", "count": covered},
            base | {"sw_now": "silent_mixed", "sw_fixed": "detected", "count": now - fixed},
            base | {"sw_now": "silent_wrong", "sw_fixed": "silent_wrong", "count": fixed}]


def test_h4a_needs_higher_dmr_coverage_without_fewer_escapes():
    parity = cell(1, "live", 900, 120, 100)
    assert report.h4a(parity + cell(2, "live", 1900, 120, 100))
    assert not report.h4a(parity + cell(2, "live", 1900, 120, 90))
    assert not report.h4a(parity + cell(2, "live", 900, 120, 100))


def test_h4b_needs_ten_percent_more_escapes_with_the_current_driver():
    parity = cell(1, "live", 900, 200, 100)
    assert report.h4b(parity + cell(2, "live", 900, 220, 100))
    assert not report.h4b(parity + cell(2, "live", 900, 219, 100))


def test_h4c_needs_both_protected_versions_within_five_percent():
    good = cell(1, "commit", 900, 105, 100) + cell(2, "commit", 900, 105, 100)
    assert report.h4c(good)
    assert not report.h4c(cell(1, "commit", 900, 105, 100) + cell(2, "commit", 900, 106, 100))


def test_every_workload_must_pass():
    rows = cell(1, "live", 900, 200, 100) + cell(2, "live", 900, 300, 100)
    assert not report.h4b(rows + cell(1, "live", 900, 200, 100, 1) + cell(2, "live", 900, 200, 100, 1))
