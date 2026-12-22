#!/usr/bin/env python3
# test_interface_fi_report.py
# Unit tests for the H5 decision rules on hand-computed counts.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import interface_fi_report as report  # noqa: E402


def cell(cfg, mode, now, fixed, workload=0):
    base = {"cfg": cfg, "workload": workload, "mode": mode, "register": "r", "bits": 1, "gate5_target": 0, "phase": "read", "block": "detected"}
    return [base | {"sw_now": "silent_wrong", "sw_fixed": "detected", "count": now}, base | {"sw_now": "detected", "sw_fixed": "hang", "count": fixed}]


def grid(**change):
    rows = []
    for cfg in (0, 1, 2):
        for mode in ("live", "commit"):
            rows += cell(cfg, mode, 1000, 1000)
            now, fixed = (1000, 900) if cfg == 0 else (500, 100)
            now, fixed = change.get(f"{mode}{cfg}", (now, fixed))
            rows += cell(cfg, mode + "_if", now, fixed)
    return rows


def test_limits_are_inclusive():
    assert (report.h5a(grid()), report.h5b(grid()), report.h5c(grid())) == (True, True, True)


def test_h5a_checks_both_protections_and_policies():
    for key in ("live1", "live2", "commit1", "commit2"):
        assert not report.h5a(grid(**{key: (500, 101)}))


def test_h5b_only_looks_at_the_commit_policy():
    assert not report.h5b(grid(commit2=(501, 100)))
    assert report.h5b(grid(live2=(999, 100)))


def test_h5c_fails_when_the_interface_alone_is_enough():
    assert not report.h5c(grid(live0=(1000, 899)))


def test_every_workload_must_pass():
    assert not report.h5a(grid() + [row | {"workload": 1} for row in grid(live1=(500, 101))])


def test_h5d_limit_is_five_percent():
    assert report.h5d({(1, 0): 1000, (1, 1): 1050})
    assert not report.h5d({(1, 0): 1000, (1, 1): 1051})


def test_flip_flop_counts_come_from_the_log():
    assert report.flip_flops("FF_COUNT ifp=1 prot=2 commit=0 yosys=55\nFF_COUNT ifp=1 prot=2 commit=1 yosys=55\n") == {(2, 1): 55}
