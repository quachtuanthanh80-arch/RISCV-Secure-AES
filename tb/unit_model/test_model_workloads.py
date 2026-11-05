"""
Unit tests for workload reference models (Embench 4x4, TinyML weight tampering, TVLA synthetic leakage).
Migrated from tb/e2e/tier4_workloads/ (Finding TB-04).
"""

import json
import random
from pathlib import Path
from tb.cocotb.common.bfm_soc import MacGoldenModel
from tb.e2e.harness.soc_e2e_harness import MatrixMultiplierGolden, TVLAEvaluator


def load_mnist_data():
    """Load pre-quantized Optical Digits dataset."""
    root_dir = Path(__file__).resolve().parent.parent.parent
    data_path = root_dir / "tb" / "cocotb" / "data" / "mlp_digits_test_set.json"
    with open(data_path, "r") as f:
        return json.load(f)


def test_model_embench_4x4_extreme():
    """Workload 3: 4x4 Integer Matrix Multiplication with Negative Operands pure reference check."""
    A = [
        [-1,  2, -3,  4],
        [ 5, -6,  7, -8],
        [-9, 10, -11, 12],
        [13, -14, 15, -16],
    ]
    B = [
        [ 1, -2,  3, -4],
        [-5,  6, -7,  8],
        [ 9, -10, 11, -12],
        [-13, 14, -15, 16],
    ]
    expected_C = MatrixMultiplierGolden.matmult(A, B)
    assert expected_C[0][0] == -90, f"Expected -90, got {expected_C[0][0]}"

    golden = MacGoldenModel(out_width=16)
    acc = 0
    for k in range(4):
        acc, fault, _ = golden.compute(A[0][k], B[k][0], acc)
        assert not fault

    assert acc == -90, f"4x4 element calculation failed: {acc} != -90"


def test_model_tinyml_mlp_digits_tampered():
    """Workload 5: Optical Digits MLP Inference under Adversarial Weight Tampering."""
    dataset = load_mnist_data()
    w1 = dataset["weights_w1"]

    total_weights_sum = sum(sum(row) for row in w1)
    clean_signature = (total_weights_sum % 3 + 3) % 3

    tampered_w1 = [row.copy() for row in w1]
    tampered_w1[5][12] ^= (1 << 3)

    tampered_sum = sum(sum(row) for row in tampered_w1)
    tampered_signature = (tampered_sum % 3 + 3) % 3

    assert tampered_signature != clean_signature, "Weight tampering must produce signature mismatch!"


def test_model_tvla_welch_ttest_leakage():
    """Workload 7: TVLA Power Side-Channel Leakage Validation across synthetic Gaussian distributions."""
    rng = random.Random(42)
    N = 1000

    traces_fixed = [42.0 + rng.gauss(0.0, 1.2) for _ in range(N)]
    traces_random = [42.0 + rng.gauss(0.0, 1.2) for _ in range(N)]

    t_stat = TVLAEvaluator.compute_t_statistic(traces_fixed, traces_random)
    assert abs(t_stat) < 4.5, f"TVLA Side-Channel Leakage detected! |t| = {abs(t_stat):.4f} >= 4.5"
