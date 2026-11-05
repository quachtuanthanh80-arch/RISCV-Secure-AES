"""
Gate Verification and Assertion Utilities for PyUVM.
"""

from pyuvm import UVM_ERROR, UVM_FATAL, UVM_INFO, UVM_WARNING


class UvmGate:
    """Assertion gate helper for PyUVM scoreboards and monitors."""

    @staticmethod
    def assert_equal(actual, expected, msg, component=None):
        if actual != expected:
            full_msg = f"{msg} | Expected: {expected}, Actual: {actual}"
            if component and hasattr(component, "logger"):
                component.logger.error(full_msg)
            raise AssertionError(full_msg)

    @staticmethod
    def assert_true(condition, msg, component=None):
        if not condition:
            if component and hasattr(component, "logger"):
                component.logger.error(msg)
            raise AssertionError(msg)
