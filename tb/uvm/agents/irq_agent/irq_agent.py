"""
PyUVM Interrupt Pulse Agent (for asynchronous IRQ assertions).
"""

from pyuvm import uvm_agent


class IrqAgent(uvm_agent):
    def __init__(self, name="IrqAgent", parent=None):
        super().__init__(name, parent)
