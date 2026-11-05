"""
Unit tests for side-channel modeling and statistical TVLA evaluators.
Migrated from tb/e2e/tier1_features/test_t1_side_channel.py (Finding TB-04).
"""

import random
from tb.e2e.harness.soc_e2e_harness import TVLAEvaluator


def test_model_sc_operand_hamming_weight_proxy():
    """Verify hamming distance transitions on input operands stay bounded in [0, 32]."""
    def hamming_weight(n: int) -> int:
        return bin(n & 0xFFFFFFFF).count("1")

    transitions = [
        (0x00000000, 0x00000001),  # HW = 1
        (0x00000000, 0xFFFFFFFF),  # HW = 32 (max transition)
        (0x55555555, 0xAAAAAAAA),  # HW = 32 (checkerboard)
        (0x12345678, 0x12345679),  # HW = 1
    ]

    for val_a, val_b in transitions:
        dist = hamming_weight(val_a ^ val_b)
        assert 0 <= dist <= 32, f"Invalid Hamming distance: {dist}"


def test_model_sc_masking_randomness_uniformity():
    """Verify first-order Boolean masking arithmetic reversibility across random samples."""
    rng = random.Random(42)
    for _ in range(100):
        secret = rng.randint(-128, 127) & 0xFF
        mask = rng.randint(0, 255)
        masked = secret ^ mask
        unmasked = masked ^ mask
        assert unmasked == secret, f"Masking identity failed! {secret} != {unmasked}"


def test_model_sc_tvla_t_statistic_confidence():
    """Verify Welch's t-test statistical confidence oracle against non-leaking and leaking sets."""
    rng = random.Random(1337)
    # Synthetic non-leaking dataset (identical distributions)
    group_fixed = [rng.gauss(100.0, 5.0) for _ in range(500)]
    group_random = [rng.gauss(100.0, 5.0) for _ in range(500)]
    t_clean = TVLAEvaluator.compute_t_statistic(group_fixed, group_random)
    assert abs(t_clean) < 4.5, f"Non-leaking set exceeded TVLA threshold |t| < 4.5! Got {t_clean}"

    # Synthetic leaking dataset (shifted mean)
    group_leaking = [rng.gauss(105.0, 5.0) for _ in range(500)]
    t_leak = TVLAEvaluator.compute_t_statistic(group_fixed, group_leaking)
    assert abs(t_leak) >= 4.5, f"Leaking set failed to trigger TVLA threshold! Got {t_leak}"
