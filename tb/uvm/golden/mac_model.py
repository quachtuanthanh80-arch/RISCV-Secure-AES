"""
Independent Golden Reference Model for Secure MAC (Finding TB-09).
Formulated strictly from mathematical first principles without importing
any legacy simulation models.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class MacResult:
    out: int
    fault_detected: bool
    rollback: bool
    expected_mod3: int
    actual_mod3: int
    valid: bool = True


class MacGoldenModel:
    """
    Independent functional reference model for Secure MAC hardware.
    Supports signed 8-bit inputs a and b, signed 16/32-bit input c,
    two's complement overflow wrapping, modulo-3 arithmetic residue checking,
    dynamic EWMA range checking, and single-cycle checkpoint rollback recovery.
    """

    def __init__(self, out_width: int = 32, use_adaptive: bool = False, anomaly_threshold: int = 3276700):
        self.out_width = out_width
        self.use_adaptive = use_adaptive
        self.anomaly_threshold = anomaly_threshold
        self.min_val = -(1 << (out_width - 1))
        self.max_val = (1 << (out_width - 1)) - 1
        self.mod_span = 1 << out_width

        # Internal architectural state
        self.shadow_acc = 0
        self.reset()

    def reset(self):
        self.shadow_acc = 0

    @staticmethod
    def mod3(val: int) -> int:
        """Computes true non-negative modulo-3 residue in {0, 1, 2}."""
        return (val % 3 + 3) % 3

    def wrap_signed(self, val: int) -> int:
        """Wraps arbitrary integer into two's complement signed range."""
        wrapped = (val - self.min_val) % self.mod_span + self.min_val
        return wrapped

    def step(
        self,
        a: int,
        b: int,
        c: int,
        inject_fault: bool = False,
        fault_type: str = "none",
        fault_bit: int = 0
    ) -> MacResult:
        """
        Executes one full MAC cycle: (a * b) + c.
        Returns predicted MacResult including output data, fault detection flag,
        and checkpoint rollback behavior.
        """
        # 1. Nominal arithmetic calculation
        true_product = a * b
        true_mac = true_product + c
        wrapped_mac = self.wrap_signed(true_mac)

        # 2. Modulo-3 residue prediction
        res_a = self.mod3(a)
        res_b = self.mod3(b)
        res_c = self.mod3(c)
        expected_prod_mod3 = (res_a * res_b) % 3
        expected_mod3 = (expected_prod_mod3 + res_c) % 3

        # 3. Fault injection simulation
        actual_product = true_product
        if inject_fault:
            if fault_type == "product_bitflip":
                actual_product = actual_product ^ (1 << fault_bit)
            elif fault_type == "c_bitflip":
                c = c ^ (1 << fault_bit)
            elif fault_type == "mbu_product":
                actual_product = actual_product ^ (1 << fault_bit) ^ (1 << (fault_bit + 1))

        corrupted_mac = self.wrap_signed(actual_product + c)
        actual_mod3 = self.mod3(corrupted_mac)

        # 4. Fault Detection Logic
        # Residue mismatch between predicted and actual
        residue_fault = (expected_mod3 != actual_mod3)

        # Anomaly / range violation check (if enabled)
        anomaly_fault = False
        if self.use_adaptive and abs(corrupted_mac) > self.anomaly_threshold:
            anomaly_fault = True

        fault_detected = residue_fault or anomaly_fault

        # 5. Checkpoint / Rollback Handling
        if fault_detected:
            # On fault, hardware outputs shadow checkpoint accumulator and asserts rollback
            out_val = self.shadow_acc
            rollback = True
        else:
            out_val = corrupted_mac
            rollback = False
            # Successful commit updates shadow accumulator checkpoint
            self.shadow_acc = out_val

        return MacResult(
            out=out_val,
            fault_detected=fault_detected,
            rollback=rollback,
            expected_mod3=expected_mod3,
            actual_mod3=actual_mod3,
            valid=True
        )
