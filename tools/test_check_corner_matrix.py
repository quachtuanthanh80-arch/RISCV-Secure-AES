#!/usr/bin/env python3
# test_check_corner_matrix.py
# Unit tests for check_corner_matrix.py: a case with a stated gap is partial, never fully covered.

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_corner_matrix as ccm  # noqa: E402


@pytest.fixture
def matrix(tmp_path, monkeypatch):
    monkeypatch.setattr(ccm, "REPO_ROOT", tmp_path)
    (tmp_path / "tb" / "corner_cases").mkdir(parents=True)
    (tmp_path / "tb" / "t.py").write_text("", encoding="utf-8")

    def write(*cases):
        body = {"corner_cases": [{"id": f"C-{i}", "block": "cpu", "description": "d", **c} for i, c in enumerate(cases)]}
        (tmp_path / "tb" / "corner_cases" / "matrix.yaml").write_text(yaml.safe_dump(body), encoding="utf-8")
    return write


def test_gap_counts_as_partial_not_covered(matrix, capsys):
    matrix({"test": "tb/t.py"}, {"test": "tb/t.py", "gap": "rs2 not driven"}, {"test": ""})
    assert ccm.check_corner_matrix() == 0
    out = capsys.readouterr().out
    assert "Covered Cases       : 1 (33.3%)" in out
    assert "Partial Cases       : 1 (33.3%)" in out
    assert "rs2 not driven" in out


def test_strict_rejects_partial_cases(matrix):
    matrix({"test": "tb/t.py", "gap": "rs2 not driven"})
    assert ccm.check_corner_matrix(strict=True) == 1
    matrix({"test": "tb/t.py"})
    assert ccm.check_corner_matrix(strict=True) == 0


def test_missing_test_file_fails(matrix):
    matrix({"test": "tb/none.py"})
    assert ccm.check_corner_matrix() == 1
