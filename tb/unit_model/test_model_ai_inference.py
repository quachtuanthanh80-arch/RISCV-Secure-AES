"""
Unit tests for AI inference pure software / algorithmic reference models.
Migrated from tb/e2e/tier1_features/test_t1_ai_inference.py (Finding TB-04).
"""

def test_model_ai_tensor_modulo3_signature():
    """Verify clean AI model weight tensor Modulo-3 signature computation."""
    weights = [12, -4, 7, 15, -8, 20]
    expected_sig = (sum(weights) % 3 + 3) % 3
    assert expected_sig == 0, f"Expected clean signature 0, got {expected_sig}"


def test_model_ai_weight_tampering_detection():
    """Verify detection of single-bit weight tampering via Modulo-3 signature mismatch."""
    clean_weights = [12, -4, 7, 15, -8, 20]
    expected_sig = (sum(clean_weights) % 3 + 3) % 3

    tampered_weights = clean_weights.copy()
    tampered_weights[2] ^= (1 << 3)  # flip bit 3: 7 -> 15 (delta = +8 != 0 mod 3)
    tampered_sig = (sum(tampered_weights) % 3 + 3) % 3

    assert tampered_sig != expected_sig, f"Tampering was not detected! Sig: {tampered_sig} == {expected_sig}"


def test_model_ai_input_dynamic_range_clamping():
    """Verify input dynamic range clamping for suppressing out-of-bound adversarial noise."""
    def clamp_int8(val: int) -> int:
        return max(-128, min(127, val))

    raw_inputs = [-200, -128, -50, 0, 75, 127, 300]
    clamped = [clamp_int8(x) for x in raw_inputs]
    expected = [-128, -128, -50, 0, 75, 127, 127]
    assert clamped == expected, f"Clamping failed: {clamped} != {expected}"


def test_model_ai_softmax_confidence_guard():
    """Verify softmax confidence margin guard against ambiguous predictions."""
    threshold = 15

    def check_confidence(logits):
        sorted_l = sorted(logits, reverse=True)
        delta = sorted_l[0] - sorted_l[1]
        return delta >= threshold, delta

    valid1, delta1 = check_confidence([100, 20, 15])
    assert valid1, f"Expected high confidence, got delta={delta1}"

    valid2, delta2 = check_confidence([52, 50, 10])
    assert not valid2, f"Expected low confidence alarm, got delta={delta2}"
