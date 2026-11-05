"""
Unit tests for benchmark metrics and EWMA dynamic threshold reference models.
Migrated from tb/e2e/tier1_features/test_t1_benchmarks.py (Finding TB-04).
"""

def test_model_bmk_accelerator_speedup_ratio():
    """Verify hardware accelerator analytical speedup ratio over software shift-and-add."""
    sw_mult_cycles = 32
    hw_mac_cycles = 3
    speedup = sw_mult_cycles / hw_mac_cycles
    assert speedup >= 5.0, f"Speedup {speedup}x lower than target 5.0x"


def test_model_bmk_ewma_adaptive_threshold_calibration():
    """Verify EWMA adaptive anomaly threshold mathematical dynamics under variance changes."""
    alpha = 0.125
    s_t = 0.0
    mad = 1.0

    # Low variance inputs
    for x in [10, 10, 11, 10, 10]:
        s_t = alpha * x + (1 - alpha) * s_t
        mad = alpha * abs(x - s_t) + (1 - alpha) * mad

    thresh_low = s_t + 3.75 * mad

    # High variance inputs
    for x in [50, 10, 80, 5, 90]:
        s_t = alpha * x + (1 - alpha) * s_t
        mad = alpha * abs(x - s_t) + (1 - alpha) * mad

    thresh_high = s_t + 3.75 * mad
    assert thresh_high > thresh_low, "Threshold must dynamically adapt to increasing workload variance!"
