"""
PyUVM Verification Environment for AXI4-Lite peripherals.
"""

from pyuvm import uvm_env
from tb.uvm.agents.axil_agent.axil_agent import AxilAgent


class AxilEnv(uvm_env):
    """UVM environment for AXI4-Lite slave testing (expanded in T10-T33)."""

    def __init__(self, name="AxilEnv", parent=None):
        super().__init__(name, parent)
        self.axil_agent = None

    def build_phase(self):
        super().build_phase()
        self.axil_agent = AxilAgent.create("axil_agent", self)
