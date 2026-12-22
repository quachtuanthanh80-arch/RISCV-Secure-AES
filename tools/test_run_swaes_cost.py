#!/usr/bin/env python3
# test_run_swaes_cost.py
# Unit test for the check that rejects a run in which Vivado merged the two DMR cores.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_swaes_cost import core_kept  # noqa: E402


def test_merged_core_is_rejected():
    assert not core_kept("COST prot=2 commit=0 ifp=0 lut_cells=3491 ff=2989 wns_synth_ns=2.677", 2)
    assert core_kept("COST prot=2 commit=0 ifp=0 lut_cells=7000 ff=5466 wns_synth_ns=2.677", 2)
    assert core_kept("COST prot=1 commit=0 ifp=0 lut_cells=4133 ff=3299 wns_synth_ns=-2.766", 1)
