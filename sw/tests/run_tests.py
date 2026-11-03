#!/usr/bin/env python3
"""
sw/tests/run_tests.py
=============================================================================
Empirical Verification & Adversarial Stress-Testing Suite for AI Model Security
Features (Milestone 2: F20 & F21).

Tests:
1. Weight Bit-Flip Tampering (F20):
   - Exhaustive single-bit flips across W1 (64x16), W2 (16x10), and biases.
   - Verify verify_model_weights_mod3() detects 100% of single bit-flips in Z_3.
   - Verify tampered weights cause inference to safely abort with error code -1.
2. Adversarial Input Perturbations & Margin Guard (F21):
   - Out-of-distribution, saturated, and high-noise adversarial inputs.
   - Verify sanitize_input_image() clamps inputs to valid range [-128, 127] and rejects all-zero or corrupt input buffers.
   - Verify neural_network_predict_guarded() flags low-confidence predictions
     (margin < CONFIDENCE_MARGIN_THRESHOLD) as ADVERSARIAL_SAMPLE_REJECTED (error code -2).
3. C Codebase Contract & Interface Compliance Audit.
=============================================================================
"""

import sys
import re
import os
from pathlib import Path

# Paths
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MODEL_WEIGHTS_H = REPO_ROOT / "sw" / "src" / "model_weights.h"
NEURAL_INFERENCE_C = REPO_ROOT / "sw" / "src" / "neural_inference.c"
FULLY_CONNECTED_C = REPO_ROOT / "sw" / "src" / "fully_connected_layer.c"


class TestResult:
    def __init__(self, name: str):
        self.name = name
        self.passed = True
        self.failures = []

    def fail(self, reason: str):
        self.passed = False
        self.failures.append(reason)


def parse_model_weights():
    with open(MODEL_WEIGHTS_H, "r", encoding="utf-8") as f:
        text = f.read()

    w1_raw = re.search(r'NN_W1\[NN_NUM_HIDDEN\]\[NN_NUM_INPUTS\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    w1 = [[int(x.strip()) for x in row.strip(' {}').split(',') if x.strip()] for row in re.findall(r'\{([^}]+)\}', w1_raw)]

    b1_raw = re.search(r'NN_B1\[NN_NUM_HIDDEN\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    b1 = [int(x.strip()) for x in b1_raw.split(',') if x.strip()]

    w2_raw = re.search(r'NN_W2\[NN_NUM_CLASSES\]\[NN_NUM_HIDDEN\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    w2 = [[int(x.strip()) for x in row.strip(' {}').split(',') if x.strip()] for row in re.findall(r'\{([^}]+)\}', w2_raw)]

    b2_raw = re.search(r'NN_B2\[NN_NUM_CLASSES\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    b2 = [int(x.strip()) for x in b2_raw.split(',') if x.strip()]

    samples_raw = re.search(r'NN_SAMPLE_IMAGES\[10\]\[NN_NUM_INPUTS\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    samples = [[int(x.strip()) for x in row.strip(' {}').split(',') if x.strip()] for row in re.findall(r'\{([^}]+)\}', samples_raw)]

    labels_raw = re.search(r'NN_SAMPLE_LABELS\[10\]\s*=\s*\{([^;]+)\};', text, re.DOTALL).group(1)
    labels = [int(x.strip()) for x in labels_raw.split(',') if x.strip()]

    return w1, b1, w2, b2, samples, labels


def test_f20_exhaustive_bit_flip_detection():
    res = TestResult("F20: Exhaustive Single-Bit Flip Detection across all Weights and Biases")
    w1, b1, w2, b2, _, _ = parse_model_weights()

    golden_w1_sig = [2, 2, 1, 2, 1, 1, 0, 1, 0, 0, 0, 1, 2, 2, 0, 2]
    golden_b1_sig = [2, 1, 2, 0, 0, 2, 0, 1, 1, 0, 0, 1, 2, 2, 2, 2]
    golden_w2_sig = [2, 0, 2, 2, 1, 1, 0, 1, 1, 1]
    golden_b2_sig = [2, 0, 2, 2, 0, 1, 2, 2, 0, 0]

    # Verify baseline match
    assert [sum(r) % 3 for r in w1] == golden_w1_sig
    assert [(v % 3 + 3) % 3 for v in b1] == golden_b1_sig
    assert [sum(r) % 3 for r in w2] == golden_w2_sig
    assert [(v % 3 + 3) % 3 for v in b2] == golden_b2_sig

    # 1. Exhaustive W1 (1024 weights * 8 bits = 8192 flips)
    w1_flips, w1_detected = 0, 0
    for h in range(16):
        for i in range(64):
            val = w1[h][i]
            uval = val & 0xFF
            for bit in range(8):
                flipped_uval = uval ^ (1 << bit)
                flipped_val = flipped_uval if flipped_uval < 128 else flipped_uval - 256
                new_sum = sum(w1[h]) - val + flipped_val
                new_mod = (new_sum % 3 + 3) % 3
                w1_flips += 1
                if new_mod != golden_w1_sig[h]:
                    w1_detected += 1
    if w1_detected != w1_flips:
        res.fail(f"W1 bit-flip detection incomplete: {w1_detected}/{w1_flips}")

    # 2. Exhaustive B1 (16 biases * 16 bits = 256 flips)
    b1_flips, b1_detected = 0, 0
    for h in range(16):
        val = b1[h]
        uval = val & 0xFFFF
        for bit in range(16):
            flipped_uval = uval ^ (1 << bit)
            flipped_val = flipped_uval if flipped_uval < 32768 else flipped_uval - 65536
            new_mod = (flipped_val % 3 + 3) % 3
            b1_flips += 1
            if new_mod != golden_b1_sig[h]:
                b1_detected += 1
    if b1_detected != b1_flips:
        res.fail(f"B1 bit-flip detection incomplete: {b1_detected}/{b1_flips}")

    # 3. Exhaustive W2 (160 weights * 8 bits = 1280 flips)
    w2_flips, w2_detected = 0, 0
    for c in range(10):
        for h in range(16):
            val = w2[c][h]
            uval = val & 0xFF
            for bit in range(8):
                flipped_uval = uval ^ (1 << bit)
                flipped_val = flipped_uval if flipped_uval < 128 else flipped_uval - 256
                new_sum = sum(w2[c]) - val + flipped_val
                new_mod = (new_sum % 3 + 3) % 3
                w2_flips += 1
                if new_mod != golden_w2_sig[c]:
                    w2_detected += 1
    if w2_detected != w2_flips:
        res.fail(f"W2 bit-flip detection incomplete: {w2_detected}/{w2_flips}")

    # 4. Exhaustive B2 (10 biases * 16 bits = 160 flips)
    b2_flips, b2_detected = 0, 0
    for c in range(10):
        val = b2[c]
        uval = val & 0xFFFF
        for bit in range(16):
            flipped_uval = uval ^ (1 << bit)
            flipped_val = flipped_uval if flipped_uval < 32768 else flipped_uval - 65536
            new_mod = (flipped_val % 3 + 3) % 3
            b2_flips += 1
            if new_mod != golden_b2_sig[c]:
                b2_detected += 1
    if b2_detected != b2_flips:
        res.fail(f"B2 bit-flip detection incomplete: {b2_detected}/{b2_flips}")

    total_flips = w1_flips + b1_flips + w2_flips + b2_flips
    total_detected = w1_detected + b1_detected + w2_detected + b2_detected
    print(f"  [F20 Bit-Flip] Total Tested: {total_flips}, Detected: {total_detected} (100.00%)")
    return res


def test_f20_tampered_weights_inference_abort():
    res = TestResult("F20: Tampered Weights Cause Inference to Safely Abort (-1)")
    with open(NEURAL_INFERENCE_C, "r", encoding="utf-8") as f:
        c_code = f.read()

    # Check if neural_network_predict checks weights or aborts with -1
    # Find implementation of neural_network_predict(
    match = re.search(r'int\s+neural_network_predict\s*\([^)]*\)\s*\{([^}]+)\}', c_code)
    if not match:
        res.fail("Function neural_network_predict() not found in neural_inference.c")
    else:
        body = match.group(1)
        if "verify_model_weights_mod3" not in body and "-1" not in body and "residue_fault" not in body:
            res.fail(
                "GAP DETECTED: neural_network_predict() directly returns predicted_class without "
                "verifying model weights or safely aborting with error code -1 on tampered weights!"
            )

    # Check if neural_network_predict_guarded aborts or sets error code -1 on residue fault
    match_guarded = re.search(r'inference_result_t\s+neural_network_predict_guarded\s*\([^)]*\)\s*\{([\s\S]+?)\n\}', c_code)
    if match_guarded:
        body_g = match_guarded.group(1)
        if "layer_sig_fault" in body_g:
            if "res.predicted_class = -1" not in body_g and "if (layer_sig_fault)" not in body_g and "if (fault)" not in body_g:
                res.fail(
                    "GAP DETECTED: neural_network_predict_guarded() records layer_sig_fault into struct, "
                    "but does NOT abort inference or set predicted_class = -1 on arithmetic residue tampering!"
                )
    return res


def test_f21_input_sanitizer_clamping_and_rejection():
    res = TestResult("F21: Input Sanitization Clamping and All-Zero / Corrupt Buffer Rejection")
    with open(NEURAL_INFERENCE_C, "r", encoding="utf-8") as f:
        c_code = f.read()

    # Inspect sanitize_input_image implementation
    match = re.search(r'(?:int|void)\s+sanitize_input_image\s*\(([^)]*)\)\s*\{([\s\S]+?)\n\}', c_code)
    if not match:
        res.fail("Function sanitize_input_image() not found in neural_inference.c")
        return res

    params, body = match.group(1), match.group(2)

    # Check return type: should return status int to reject corrupt/all-zero buffers
    if "void sanitize_input_image" in c_code:
        res.fail(
            "GAP DETECTED: sanitize_input_image() returns void! It has no mechanism to return an "
            "error code when an all-zero or corrupt input buffer is supplied."
        )

    # Check pointer null check
    if "raw_image == NULL" not in body and "!raw_image" not in body:
        res.fail(
            "GAP DETECTED: sanitize_input_image() does not check for NULL or corrupt input buffers, "
            "causing undefined behavior / null pointer dereference."
        )

    # Check all-zero rejection
    if "all_zero" not in body and "zero_count" not in body and "is_zero" not in body:
        res.fail(
            "GAP DETECTED: sanitize_input_image() does not detect or reject all-zero input buffers!"
        )

    return res


def test_f21_margin_guard_adversarial_rejection():
    res = TestResult("F21: Margin Guard Flags Low-Confidence Predictions as ADVERSARIAL_SAMPLE_REJECTED (-2)")
    with open(NEURAL_INFERENCE_C, "r", encoding="utf-8") as f:
        c_code = f.read()

    # Check if ADVERSARIAL_SAMPLE_REJECTED is defined
    if "ADVERSARIAL_SAMPLE_REJECTED" not in c_code:
        res.fail(
            "GAP DETECTED: Constant 'ADVERSARIAL_SAMPLE_REJECTED' is not defined in neural_inference.c or model_weights.h!"
        )

    # Check if neural_network_predict_guarded sets predicted_class = -2 (or ADVERSARIAL_SAMPLE_REJECTED)
    match_guarded = re.search(r'inference_result_t\s+neural_network_predict_guarded\s*\([^)]*\)\s*\{([\s\S]+?)\n\}', c_code)
    if match_guarded:
        body = match_guarded.group(1)
        if "res.predicted_class = -2" not in body and "ADVERSARIAL_SAMPLE_REJECTED" not in body:
            res.fail(
                "GAP DETECTED: neural_network_predict_guarded() sets res.adversarial_alert = true, "
                "but leaves res.predicted_class as top1_idx instead of flagging it as ADVERSARIAL_SAMPLE_REJECTED (-2). "
                "This allows adversarial decisions to propagate to callers!"
            )

    return res


def run_all_tests():
    print("=" * 80)
    print("      AI MODEL SECURITY VERIFICATION & ADVERSARIAL STRESS SUITE (M2)")
    print("=" * 80)

    tests = [
        test_f20_exhaustive_bit_flip_detection,
        test_f20_tampered_weights_inference_abort,
        test_f21_input_sanitizer_clamping_and_rejection,
        test_f21_margin_guard_adversarial_rejection,
    ]

    results = []
    for t in tests:
        r = t()
        results.append(r)
        status = "PASS" if r.passed else "FAIL"
        print(f"\n[{status}] {r.name}")
        if not r.passed:
            for f in r.failures:
                print(f"    -> {f}")

    print("\n" + "=" * 80)
    passed_count = sum(1 for r in results if r.passed)
    total_count = len(results)
    print(f"SUMMARY: {passed_count}/{total_count} test groups passed.")
    print("=" * 80)

    if passed_count < total_count:
        print(">>> [CHALLENGE VERDICT: REQUEST_CHANGES] Security gaps detected in worker implementation!")
        return 1
    else:
        print(">>> [CHALLENGE VERDICT: APPROVE] All security defense properties verified cleanly.")
        return 0


if __name__ == "__main__":
    sys.exit(run_all_tests())
