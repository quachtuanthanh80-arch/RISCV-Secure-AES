"""
PyUVM Memory Wait-State Agent (for wait-state memory models and backpressure).
"""

from pyuvm import uvm_agent


class MemWaitAgent(uvm_agent):
    def __init__(self, name="MemWaitAgent", parent=None):
        super().__init__(name, parent)
