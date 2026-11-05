"""
Unit tests for MAC arithmetic boundaries and Modulo-3 residue normalization reference models.
Migrated from tb/e2e/tier2_boundaries/test_t2_operand_extremes.py (Finding TB-04).
"""

from tb.cocotb.common.bfm_soc import MacGoldenModel


def test_model_op_max_pos_int8_mult():
    """TC 2.1: Max positive signed INT8 multiplication (+127 * +127 = 16129)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(127, 127, 0)
    assert expected_out == 16129 and not fault, "Golden model mismatch"


def test_model_op_max_neg_int8_mult():
    """TC 2.2: Max negative signed INT8 multiplication (-128 * -128 = 16384)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(-128, -128, 0)
    assert expected_out == 16384 and not fault, "Golden model mismatch"


def test_model_op_mixed_extremes_mult():
    """TC 2.3: Alternating sign extremes (+127 * -128 = -16256)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(127, -128, 0)
    assert expected_out == -16256 and not fault, "Golden model mismatch"


def test_model_op_zero_operands():
    """TC 2.4: Zero operands (0 * 0 + 0 = 0)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(0, 0, 0)
    assert expected_out == 0 and not fault, "Golden model mismatch"


def test_model_op_zero_multiplier_non_zero_c():
    """TC 2.5: Zero multiplier with non-zero accumulator (0 * 127 + 55 = 55)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(0, 127, 55)
    assert expected_out == 55 and not fault, "Golden model mismatch"


def test_model_op_one_multiplier():
    """TC 2.6: Multiplicative identity (+1 * X = X)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(1, 99, 0)
    assert expected_out == 99 and not fault, "Golden model mismatch"


def test_model_op_neg_one_multiplier():
    """TC 2.7: Multiplicative inversion (-1 * X = -X)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(-1, 99, 0)
    assert expected_out == -99 and not fault, "Golden model mismatch"


def test_model_op_accumulator_max_pos_bound():
    """TC 2.8: Positive accumulator boundary (+32767)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(0, 0, 32767)
    assert expected_out == 32767 and not fault, "Golden model mismatch"


def test_model_op_accumulator_min_neg_bound():
    """TC 2.9: Negative accumulator boundary (-32768)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(0, 0, -32768)
    assert expected_out == -32768 and not fault, "Golden model mismatch"


def test_model_op_modulo3_residue_zero():
    """TC 2.10: Modulo-3 congruence edge: r_a=0, r_b=0 => r=0."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(6, 9, 3)
    assert not fault, "Should not flag fault on multiples of 3"


def test_model_op_modulo3_residue_one():
    """TC 2.11: Modulo-3 congruence edge: r_a=1, r_b=1 => r=1."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(4, 7, 1)
    assert not fault, "Residue 1 check failed"


def test_model_op_modulo3_residue_two_squared():
    """TC 2.12: Modulo-3 residue wrap-around: 2 * 2 = 4 = 1 mod 3."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(5, 5, 0)
    assert not fault, "Residue wrap-around check failed"


def test_model_op_negative_residue_normalization():
    """TC 2.13: Negative operand residue normalization (-1 = 2 mod 3, -2 = 1 mod 3)."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(-1, -2, -4)
    assert expected_out == -2 and not fault, "Negative residue normalization failed"
