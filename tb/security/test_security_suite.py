"""
tb/security/test_security_suite.py
=============================================================================
Unit & Integration Test Suite for Milestone 3 Security Verification Suite
=============================================================================
Covers:
- Feature F22: fault_injector.py (SEU, Regfile Parity, Poison Alarm, Reset Glitch)
- Feature F23: side_channel_tracer.py & tvla_evaluator.py (HW, HD, Welch t-test, TVLA)
- Feature F24: adversarial_ai_tester.py (Forward pass, FGSM, Margin Guard, Z_3 Tampering)
- Feature F25: run_security_suite.py (V01 - V10 Criteria Scoring & Integration)
=============================================================================
"""

import sys
from pathlib import Path
import pytest
import numpy as np

# Ensure workspace root is in sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tb.security.fault_injector import (
    FaultInjector, FaultCampaignConfig, FaultType, TargetSubsystem,
    FaultOutcome, RegfileByteParityModel, SecureMacModel, ResetGlitchFilterModel
)
from tb.security.side_channel_tracer import SideChannelTracer, PowerModelType
from tb.security.tvla_evaluator import TVLAEvaluator, WelfordAccumulator
from tb.security.adversarial_ai_tester import (
    AdversarialAITester, ADVERSARIAL_SAMPLE_REJECTED, MODEL_WEIGHTS_TAMPERED,
    CONFIDENCE_MARGIN_THRESHOLD
)
from tb.security.run_security_suite import MasterSecuritySuite


# =============================================================================
# FEATURE F22 TESTS: FAULT INJECTOR
# =============================================================================

def test_f22_regfile_parity_odd_parity_calculation():
    """Verify odd parity calculation ~(^byte) on 8-bit values."""
    emu = RegfileByteParityModel()
    assert emu.calc_odd_parity(0x00) == 1
    assert emu.calc_odd_parity(0x01) == 0
    assert emu.calc_odd_parity(0xFF) == 1  # 8 ones: ^(8 ones) = 0 -> ~0 = 1
    assert emu.calc_odd_parity(0xAA) == 1  # 4 ones: ^(4 ones) = 0 -> ~0 = 1
    assert emu.calc_odd_parity(0x55) == 1


def test_f22_regfile_single_bit_flip_detection():
    """Verify 100% single-bit parity fault detection on CPU regfile."""
    emu = RegfileByteParityModel()
    for reg in range(1, 32):
        emu.write_reg(reg, 0x12345678)
        for bit in range(32):
            orig = emu.regs[reg]
            emu.regs[reg] = orig ^ (1 << bit)
            _, fault = emu.read_reg(reg)
            emu.regs[reg] = orig
            assert fault is True, f"Failed to detect single-bit flip at reg x{reg}, bit {bit}"


def test_f22_regfile_x0_immunity():
    """Verify x0 is hardwired to 0 and permanently immune to parity faults."""
    emu = RegfileByteParityModel()
    emu.write_reg(0, 0xDEADBEEF)
    val, fault = emu.read_reg(0)
    assert val == 0
    assert fault is False


def test_f22_mac_ced_seu_detection_and_rollback():
    """Verify Modulo-3 CED detects single-bit errors and executes rollback."""
    mac = SecureMacModel()
    # Execute clean step
    mac.execute_mac_step(10, 5, 20)
    checkpoint = mac.shadow_acc

    # Inject single bit flip on multiplier product (bit 3)
    out, outcome, sigs = mac.execute_mac_step(10, 5, 20, inject_prod_fault_mask=(1 << 3))
    assert outcome == FaultOutcome.DETECTED_AND_RECOVERED
    assert sigs["disagreement"] is True
    assert sigs["rollback"] is True
    assert out == checkpoint


def test_f22_mac_checkpoint_poisoning_alarm():
    """Verify corrupted shadow accumulator causes safe 0 clamp and IRQ."""
    mac = SecureMacModel()
    mac.execute_mac_step(15, -4, 50)

    # Poison shadow accumulator checkpoint (flip bit 5)
    out, outcome, sigs = mac.execute_mac_step(
        15, -4, 50,
        inject_prod_fault_mask=(1 << 2),
        inject_shadow_fault_mask=(1 << 5)
    )
    assert outcome == FaultOutcome.DETECTED_AND_CLAMPED
    assert out == 0
    assert sigs["rollback"] is False
    assert sigs["shadow_acc_corrupted"] is True
    assert sigs["irq"] is True


def test_f22_reset_glitch_filter_suppression():
    """Verify pulses < 3 clock periods (< 30ns) are suppressed by filter."""
    filter_emu = ResetGlitchFilterModel(filter_cycles=3, clock_period_ns=10.0)

    # Sub-cycle glitches: 0.5ns, 1.0ns, 5.0ns, 8.5ns
    for g in [0.5, 1.0, 5.0, 8.5]:
        suppressed, flag, _ = filter_emu.simulate_pulse(g)
        assert suppressed is True, f"Glitch {g}ns was not suppressed!"
        assert flag is True, f"Glitch flag did not pulse for {g}ns!"

    # Multi-cycle glitch < 30ns: 25.0ns
    suppressed, flag, _ = filter_emu.simulate_pulse(25.0)
    assert suppressed is True

    # Legitimate reset: 35.0ns
    suppressed, _, _ = filter_emu.simulate_pulse(35.0)
    assert suppressed is False


# =============================================================================
# FEATURE F23 TESTS: SIDE-CHANNEL & TVLA EVALUATOR
# =============================================================================

def test_f23_hamming_weight_and_distance():
    """Verify Hamming Weight and Hamming Distance calculations."""
    assert SideChannelTracer.hamming_weight(0x00) == 0
    assert SideChannelTracer.hamming_weight(0x0F) == 4
    assert SideChannelTracer.hamming_weight(0xFFFFFFFF) == 32
    assert SideChannelTracer.hamming_distance(0x00, 0x01) == 1
    assert SideChannelTracer.hamming_distance(0x55555555, 0xAAAAAAAA) == 32


def test_f23_welford_accumulator_convergence():
    """Verify streaming Welford mean and variance match numpy."""
    np.random.seed(42)
    acc = WelfordAccumulator(trace_len=4)
    data = np.random.normal(loc=5.0, scale=2.0, size=(100, 4))
    for row in data:
        acc.update(row)

    np.testing.assert_allclose(acc.mean, np.mean(data, axis=0), rtol=1e-5)
    np.testing.assert_allclose(acc.variance, np.var(data, axis=0, ddof=1), rtol=1e-5)


def test_f23_tvla_synthetic_oracle():
    """Verify TVLA evaluator flags null data as PASS and leaking data as FAIL."""
    res_null = TVLAEvaluator.evaluate_synthetic(num_samples=1000, effect_size=0.0)
    assert res_null.test_passed is True
    assert res_null.max_t_statistic < 4.5

    res_leaking = TVLAEvaluator.evaluate_synthetic(num_samples=1000, effect_size=1.0)
    assert res_leaking.test_passed is False
    assert res_leaking.max_t_statistic >= 4.5


def test_f23_unprotected_vs_protected_mac_leakage():
    """Verify unprotected MAC exhibits |t| >= 4.5 while protected MAC achieves |t| < 4.5."""
    tracer = SideChannelTracer()
    t_fixed_unprot, t_rand_unprot, _ = tracer.generate_fixed_vs_random_campaign(
        num_traces=1500,
        protected=False,
        seed=42
    )
    res_unprot = TVLAEvaluator.evaluate(t_fixed_unprot, t_rand_unprot, threshold=4.5)
    assert res_unprot.test_passed is False, f"Expected unprotected MAC to fail TVLA, got max |t|={res_unprot.max_t_statistic}"
    assert res_unprot.max_t_statistic >= 4.5

    t_fixed_prot, t_rand_prot, _ = tracer.generate_fixed_vs_random_campaign(
        num_traces=1500,
        protected=True,
        seed=42
    )
    res_prot = TVLAEvaluator.evaluate(t_fixed_prot, t_rand_prot, threshold=4.5)
    assert res_prot.test_passed is True, f"Expected protected MAC to pass TVLA, got max |t|={res_prot.max_t_statistic}"
    assert res_prot.max_t_statistic < 4.5


# =============================================================================
# FEATURE F24 TESTS: ADVERSARIAL AI TESTER
# =============================================================================

def test_f24_forward_raw_and_sanitized():
    """Verify bit-exact execution of raw vs sanitized forward passes."""
    tester = AdversarialAITester()
    sample0 = np.array(tester.samples[0]["inputs"], dtype=np.int32)
    pred_raw, margin_raw, logits_raw, h1_raw = tester.forward_raw(sample0)
    assert pred_raw == tester.samples[0]["true_label"]
    assert margin_raw > 0

    pred_san, margin_san, logits_san, h1_san = tester.forward_sanitized(sample0)
    assert pred_san == tester.samples[0]["true_label"]


def test_f24_margin_guard_rejection():
    """Verify that inputs with margin < 250 are rejected with ADVERSARIAL_SAMPLE_REJECTED."""
    tester = AdversarialAITester()
    # Test all-zero input guard
    all_zero = np.zeros(64, dtype=np.int32)
    res_zero = tester.forward_guarded(all_zero)
    assert res_zero["predicted_class"] == ADVERSARIAL_SAMPLE_REJECTED
    assert res_zero["alert"] is True

    # Test targeted adversarial sample with margin < 250
    margin_eval = tester.test_margin_guard_detection()
    assert margin_eval["passed"] is True
    assert margin_eval["interception_rate_pct"] == 100.0


def test_f24_exhaustive_bit_flip_tampering():
    """Verify 100% detection of all 9,888 single-bit weight tampering flips in Z_3."""
    tester = AdversarialAITester()
    res = tester.test_weight_tampering_exhaustive()
    assert res["passed"] is True
    assert res["total_flips_tested"] == 9888
    assert res["total_detected"] == 9888
    assert res["detection_rate_pct"] == 100.0


def test_f24_mbu_weight_tampering_rate():
    """Verify multi-bit weight tampering detection rate >= 95.0%."""
    tester = AdversarialAITester()
    res = tester.test_weight_tampering_mbu(trials=500, seed=42)
    assert res["passed"] is True
    assert res["detection_rate_pct"] >= 95.0


def test_f24_fgsm_evasion_mitigation():
    """Verify dual-stage input sanitization achieves >= 40.0% evasion reduction."""
    tester = AdversarialAITester()
    res = tester.test_adversarial_evasion_rates(eps_list=[2, 4])
    assert res["passed"] is True
    assert res["overall_evasion_reduction_pct"] >= 40.0


# =============================================================================
# FEATURE F25 TESTS: MASTER SUITE ORCHESTRATION & CRITERIA
# =============================================================================

def test_f25_master_suite_criteria_v01_to_v10(tmp_path):
    """Integration test running master security suite, scoring V01-V10."""
    suite = MasterSecuritySuite(quick_mode=True)
    report_file = tmp_path / "test_security_report.md"
    json_file = tmp_path / "test_security_report.json"

    passed = suite.run_suite(
        run_all=True,
        report_path=report_file,
        json_path=json_file
    )
    assert passed is True, "Master security suite failed one or more criteria!"
    assert report_file.exists()
    assert json_file.exists()
    assert len(suite.criteria_evaluations) == 10
    assert all(c.passed for c in suite.criteria_evaluations)
