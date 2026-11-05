"""
PyUVM Verification Environment for RISC-V CPU Core.
"""

from pyuvm import uvm_env
from tb.uvm.agents.mem_wait_agent.mem_wait_agent import MemWaitAgent
from tb.uvm.agents.irq_agent.irq_agent import IrqAgent
from tb.uvm.agents.fault_agent.fault_agent import FaultAgent


class CpuEnv(uvm_env):
    """UVM environment for CPU core verification (expanded in T10-T33)."""

    def __init__(self, name="CpuEnv", parent=None):
        super().__init__(name, parent)
        self.mem_agent = None
        self.irq_agent = None
        self.fault_agent = None

    def build_phase(self):
        super().build_phase()
        self.mem_agent = MemWaitAgent.create("mem_agent", self)
        self.irq_agent = IrqAgent.create("irq_agent", self)
        self.fault_agent = FaultAgent.create("fault_agent", self)
