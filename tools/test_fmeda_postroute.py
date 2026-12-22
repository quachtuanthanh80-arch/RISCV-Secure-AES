#!/usr/bin/env python3
# test_fmeda_postroute.py
# Unit tests for fmeda_postroute.py on hand-computed numbers.

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fmeda_postroute as fmeda  # noqa: E402


def reg(bits, trials, sdc=0, hang=0, zero=0, flagged=0, retry_only=0, torn=0):
    return {"register": "r", "mode": "AW_with_W", "bits": bits, "trials": trials, "sdc": sdc, "sdc_alert_cleared": 0,
            "zero_silent": zero, "hang": hang, "wrong_flagged": flagged, "correct_flagged": 0, "wrong_retry_only": retry_only, "retry_during_read": torn}


def test_flip_flop_metrics_count_silent_zero_and_hang_as_residual():
    got = fmeda.ff_metrics([reg(9, 900, flagged=90), reg(1, 100, sdc=5, hang=3, zero=2)])
    assert got["residual_pct"] == pytest.approx(1.0)
    assert got["dc_pct"] == pytest.approx(90.0)


def test_wrong_ciphertext_with_only_the_retry_flag_is_residual():
    got = fmeda.ff_metrics([reg(1, 100, retry_only=1, torn=3, flagged=6)])
    assert got["residual"] == 4
    assert got["dc_pct"] == pytest.approx(60.0)


def test_unmeasured_luts_give_a_range_not_a_single_value():
    lut = {"measured": 80.0, "unmeasured": 20.0, "residual_measured": 0.0}
    low, high = fmeda.spfm_range(100, 1.0, lut)
    assert low == pytest.approx(100 * (1 - (1.0 + 20.0) / 200))
    assert high == pytest.approx(100 * (1 - 1.0 / 200))


def test_core_luts_are_split_by_yosys_share():
    weights = {"yosys_core_cells": 1000, "submodule_weights": {"sbox": 500, "mixcolumns": 100, "keysched": 200,
                                                                "state_reg": 100, "key_regs": 50}}
    cells = {sm: {"dangerous": 10, "undetected": und} for sm, und in (("sbox", 5), ("mixcolumns", 0), ("keysched", 0))}
    got = fmeda.lut_split(core_lut=900, axi_lut=100, weights=weights, core_ff=100, cells=cells)
    assert got["measured"] == pytest.approx(800)
    assert got["unmeasured"] == pytest.approx(200)
    assert got["residual_measured"] == pytest.approx(250)


def test_hier_report_rows_are_read_by_instance():
    text = ("| aes256_axi | (top) | 2154 | 2154 | 0 | 0 | 1293 | 0 | 0 | 0 |\n"
            "|   u_aes_core | aes256_core | 2146 | 2146 | 0 | 0 | 612 | 0 | 0 | 0 |\n")
    assert fmeda.hier_row(text, "aes256_axi") == (2154, 1293)
    assert fmeda.hier_row(text, "u_aes_core") == (2146, 612)
