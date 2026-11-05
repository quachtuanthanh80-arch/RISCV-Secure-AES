"""
PyUVM Verification Environment for Full SoC / Top Module.
"""

from pyuvm import uvm_env
from tb.uvm.agents.axil_agent.axil_agent import AxilAgent
from tb.uvm.agents.fault_agent.fault_agent import FaultAgent
from tb.uvm.agents.irq_agent.irq_agent import IrqAgent


class SocEnv(uvm_env):
    """UVM environment for Top SoC verification (expanded in T10-T33)."""

    def __init__(self, name="SocEnv", parent=None):
        super().__init__(name, parent)
        self.axil_agent = None
        self.fault_agent = None
        self.irq_agent = None

    def build_phase(self):
        super().build_phase()
        self.axil_agent = AxilAgent.create("axil_agent", self)
        self.fault_agent = FaultAgent.create("fault_agent", self)
        self.irq_agent = IrqAgent.create("irq_agent", self)
