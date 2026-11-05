"""
Unit tests for cross-feature interaction reference models under fault injection.
Migrated from tb/e2e/tier3_pairwise/test_t3_cross_interactions.py (Finding TB-04).
"""

from tb.cocotb.common.bfm_soc import MacGoldenModel


def test_model_t3_adversarial_input_during_burst_fault():
    """TC 3.6: Adversarial boundary input sample during burst fault injection."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(127, -128, 0, fault_injected=True)
    assert fault and rollback, "CED must catch fault even on extreme operands"
    assert expected_out == 0, "Rollback to shadow (0) expected"


def test_model_t3_negative_mac_underflow_with_irq():
    """TC 3.13: Negative MAC product under signed underflow with pending IRQ."""
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(-128, 127, -1000, fault_injected=True)
    assert fault and rollback, "Fault flagged correctly"
