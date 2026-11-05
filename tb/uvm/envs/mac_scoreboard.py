"""
PyUVM Scoreboard for Secure MAC verification.
Validates DUT output transactions against independent MacGoldenModel
and records functional coverage.
"""

from pyuvm import uvm_subscriber, UVM_ERROR, UVM_INFO
from tb.uvm.common.seq_item import MacSeqItem
from tb.uvm.golden.mac_model import MacGoldenModel, MacResult
from tb.uvm.envs.mac_coverage import MacCoverage


class MacScoreboard(uvm_subscriber):
    """Transaction scoreboard comparing DUT against Golden Model."""

    def __init__(self, name="MacScoreboard", parent=None):
        super().__init__(name, parent)
        self.golden = MacGoldenModel(out_width=32, use_adaptive=False)
        self.coverage = MacCoverage()
        self.checked_count = 0
        self.mismatch_count = 0

    def write(self, item: MacSeqItem):
        """Processes transaction from MacMonitor analysis port."""
        expected: MacResult = self.golden.step(
            a=item.a,
            b=item.b,
            c=item.c
        )

        # 1. Functional check: Output data
        if item.out != expected.out:
            self.mismatch_count += 1
            msg = (
                f"MAC Output Mismatch! inputs: (a={item.a}, b={item.b}, c={item.c}) | "
                f"DUT out={item.out}, Golden out={expected.out}"
            )
            self.logger.error(msg)
            raise AssertionError(msg)

        # 2. Functional check: Fault detected flag
        if item.fault_detected != expected.fault_detected:
            self.mismatch_count += 1
            msg = (
                f"MAC Fault Detected Mismatch! inputs: (a={item.a}, b={item.b}, c={item.c}) | "
                f"DUT fault_detected={item.fault_detected}, Golden={expected.fault_detected}"
            )
            self.logger.error(msg)
            raise AssertionError(msg)

        # 3. Functional check: Rollback flag
        if item.rollback != expected.rollback:
            self.mismatch_count += 1
            msg = (
                f"MAC Rollback Mismatch! inputs: (a={item.a}, b={item.b}, c={item.c}) | "
                f"DUT rollback={item.rollback}, Golden={expected.rollback}"
            )
            self.logger.error(msg)
            raise AssertionError(msg)

        # Sample functional coverage
        self.coverage.sample(item)
        self.checked_count += 1

    def check_phase(self):
        super().check_phase()
        if self.checked_count == 0:
            raise AssertionError("Scoreboard received 0 transactions!")
        if self.mismatch_count > 0:
            raise AssertionError(f"Scoreboard recorded {self.mismatch_count} mismatches!")

    def report_phase(self):
        super().report_phase()
        self.logger.info(
            f"MacScoreboard verified {self.checked_count} transactions with {self.mismatch_count} mismatches."
        )
