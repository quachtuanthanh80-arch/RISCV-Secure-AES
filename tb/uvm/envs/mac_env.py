"""
PyUVM Verification Environment for Secure MAC.
Integrates MacAgent, FaultAgent, and MacScoreboard.
"""

from pyuvm import uvm_env
from tb.uvm.agents.mac_agent.mac_agent import MacAgent
from tb.uvm.agents.fault_agent.fault_agent import FaultAgent
from .mac_scoreboard import MacScoreboard


class MacEnv(uvm_env):
    """Complete UVM verification environment for secure_mac."""

    def __init__(self, name="MacEnv", parent=None):
        super().__init__(name, parent)
        self.mac_agent = None
        self.fault_agent = None
        self.scoreboard = None

    def build_phase(self):
        super().build_phase()
        self.mac_agent = MacAgent.create("mac_agent", self)
        self.fault_agent = FaultAgent.create("fault_agent", self)
        self.scoreboard = MacScoreboard.create("scoreboard", self)

    def connect_phase(self):
        super().connect_phase()
        self.mac_agent.monitor.analysis_port.connect(self.scoreboard.analysis_export)
