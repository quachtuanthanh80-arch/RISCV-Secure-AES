#!/usr/bin/env python3
# test_matched_fi_report.py
# Unit tests for matched_fi_report.py on hand-computed counts.

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matched_fi_report as report  # noqa: E402


def row(count, block="correct", now="correct", fixed="correct", phase="encrypt", target=1, workload=0, cfg=1, register="r"):
    return {"cfg": cfg, "workload": workload, "mode": "AW_with_W", "register": register, "gate5_target": target, "phase": phase,
            "block": block, "block_late": block, "block_inputs": block, "sw_now": now, "sw_fixed": fixed, "count": count}


def test_recovered_and_detected_are_covered_and_silent_or_hang_is_residual():
    rows = [row(3, "recovered"), row(5, "detected"), row(1, "silent_mixed"), row(1, "hang"), row(90)]
    got = report.coverage(rows, "block")
    assert (got["covered"], got["residual"], got["trials"]) == (8, 2, 100)
    assert got["dc"] == pytest.approx(80.0)


def test_tail_faults_are_outside_the_common_list():
    rows = [row(4, "detected"), row(6, "hang", phase="tail")]
    assert report.coverage(report.common(rows), "block")["trials"] == 4


def test_coverage_without_dangerous_faults_is_undefined():
    assert report.coverage([row(10)], "block")["dc"] is None


def h1_rows(fixed_residual, workload=0):
    keep = 100 - fixed_residual
    return [row(keep, "detected", "detected", "detected", workload=workload),
            row(fixed_residual, "detected", "silent_wrong", "silent_wrong", workload=workload)]


def test_h1_needs_a_one_point_gap_in_every_workload():
    assert report.h1_holds(h1_rows(1) + h1_rows(5, workload=1), cfg=1)
    assert not report.h1_holds(h1_rows(0) + h1_rows(5, workload=1), cfg=1)


def test_h1_fails_when_software_coverage_is_the_higher_one():
    rows = [row(50, "silent_wrong", "detected", "detected"), row(50, "detected", "detected", "detected")]
    assert not report.h1_holds(rows, cfg=1)
