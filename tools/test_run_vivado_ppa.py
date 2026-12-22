#!/usr/bin/env python3
# test_run_vivado_ppa.py
# Unit tests for the preconditions and the IMEM size check of run_vivado_ppa.py.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_vivado_ppa as ppa  # noqa: E402

UTIL = "| Block RAM Tile    |    {} |     0 |          0 |       140 |  1.43 |\n"


def test_soc_with_uninitialized_imem_is_rejected():
    assert ppa.memory_error("soc", UTIL.format(2)) is not None
    assert ppa.memory_error("soc", "no memory table") is not None


def test_soc_with_full_imem_and_ip_without_bram_pass():
    assert ppa.memory_error("soc", UTIL.format(4)) is None
    assert ppa.memory_error("ip", UTIL.format(0)) is None


def test_dirty_tree_and_missing_image_are_rejected(tmp_path):
    image = tmp_path / "imem.hex"
    assert ppa.input_error([], image) is not None
    image.write_text("00000013\n", encoding="utf-8")
    assert ppa.input_error([], image) is None
    assert ppa.input_error([" M rtl/cpu/imem.sv"], image) is not None
