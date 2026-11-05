"""
Base Test for PyUVM Verification Environments.
"""

import os
from pathlib import Path
from pyuvm import ConfigDB, uvm_test


class UvmBaseTest(uvm_test):
    """Common base class for all PyUVM tests."""

    def __init__(self, name="UvmBaseTest", parent=None):
        super().__init__(name, parent)
        self.seed = int(os.environ.get("UVM_SEED", 42))
        self.test_passed = True
        self.error_count = 0

    def build_phase(self):
        super().build_phase()
        ConfigDB().set(None, "*", "TEST_SEED", self.seed)

    def report_phase(self):
        super().report_phase()
        if self.error_count > 0:
            self.test_passed = False
            self.logger.error(f"Test failed with {self.error_count} errors. Seed={self.seed}")
        else:
            self.logger.info(f"Test passed successfully! Seed={self.seed}")
