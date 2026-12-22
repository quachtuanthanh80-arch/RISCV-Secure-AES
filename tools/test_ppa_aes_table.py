#!/usr/bin/env python3
# test_ppa_aes_table.py
# Unit tests for ppa_aes_table.py on synthetic Vivado reports: values, overhead and rejection of bad runs.

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ppa_aes_table as table  # noqa: E402


def write_run(root, scope, cfg, lut, commit="a" * 40, state="Physopt postRoute", part="xc7z020clg400-1", period="10.000",
              wns="0.034", summary_wns=None, tpws="0.000", version="2026.1"):
    tag = f"{scope}_cfg{cfg}"
    (root / f"{tag}.gate.txt").write_text(
        f"commit={commit} top={table.TOPS[scope]} cfg_mode={cfg} part={part} period_ns={period} "
        f"flow=OOC_post_route\nWNS_ns={wns} WHS_ns=0.144 FMAX_MHz=100.34\n", encoding="utf-8")
    (root / f"{tag}.util.txt").write_text(
        f"| Tool Version : Vivado v.{version} (win64) Build 1\n| Design State : {state}\n| Slice LUTs* | {lut} | 0 | 0 | 53200 | 1.0 |\n| Slice Registers | 200 | 0 | 0 | 106400 | 1.0 |\n"
        "| Block RAM Tile | 4 | 0 | 0 | 140 | 2.86 |\n| DSPs | 0 | 0 | 0 | 220 | 0.00 |\n", encoding="utf-8")
    (root / f"{tag}.power.txt").write_text(
        "| Design State : routed\n| Total On-Chip Power (W)  | 0.193 |\n| Dynamic (W) | 0.089 |\n| Device Static (W) | 0.104 |\n",
        encoding="utf-8")
    head = "WNS(ns) TNS(ns) TNS_Failing_Endpoints TNS_Total_Endpoints WHS(ns) THS(ns) THS_Failing_Endpoints THS_Total_Endpoints " \
           "WPWS(ns) TPWS(ns) TPWS_Failing_Endpoints TPWS_Total_Endpoints"
    (root / f"{tag}.summary.txt").write_text(
        f"| Design Timing Summary\n\n    {head}\n    {'-' * 80}\n"
        f"      {summary_wns or wns}  0.000  0  99  0.144  0.000  0  99  3.750  {tpws}  0  99\n", encoding="utf-8")


@pytest.fixture
def reports(tmp_path):
    for scope in table.TOPS:
        for cfg in (0, 1, 2):
            write_run(tmp_path, scope, cfg, lut=(1000 if scope == "soc" else 100) * (cfg + 2))
    return tmp_path


def run(reports):
    return table.main(["--reports", str(reports), "--out", str(reports / "out")])


def test_overhead_uses_cfg0_of_the_same_scope(reports):
    assert run(reports) == 0
    rows = list(csv.DictReader((reports / "out" / "ppa_table.csv").open(encoding="utf-8")))
    got = {(r["scope"], r["cfg_mode"]): (float(r["lut"]), float(r["lut_ovh_pct"])) for r in rows}
    assert got[("soc", "2")] == (4000, 100.0)
    assert got[("ip", "1")] == (300, 50.0)


def test_runs_of_different_commits_are_rejected(reports):
    write_run(reports, "ip", 2, 400, commit="b" * 40)
    assert run(reports) == 1


def test_unrouted_design_is_rejected(reports):
    write_run(reports, "soc", 1, 3000, state="Physopt postPlace")
    assert run(reports) == 1


def test_missing_report_is_rejected(reports):
    (reports / "soc_cfg0.power.txt").unlink()
    assert run(reports) == 1


@pytest.mark.parametrize("bad", [
    {"commit": "UNKNOWN"}, {"part": "xc7z045ffg900-1"}, {"period": "12.000"}, {"version": "2019.1"},
    {"wns": "-1.500"}, {"summary_wns": "-0.200"}, {"tpws": "-0.100"}])
def test_same_defect_in_every_run_is_rejected(reports, bad):
    for scope in table.TOPS:
        for cfg in (0, 1, 2):
            write_run(reports, scope, cfg, 1000, **bad)
    assert run(reports) == 1
