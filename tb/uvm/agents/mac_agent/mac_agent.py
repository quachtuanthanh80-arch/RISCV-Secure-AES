"""
PyUVM Agent for Secure MAC interface.
"""

from pyuvm import uvm_active_passive_enum, uvm_agent
from .mac_driver import MacDriver
from .mac_monitor import MacMonitor
from .mac_sequencer import MacSequencer


class MacAgent(uvm_agent):
    def __init__(self, name="MacAgent", parent=None):
        super().__init__(name, parent)
        self.driver = None
        self.monitor = None
        self.sequencer = None

    def build_phase(self):
        super().build_phase()
        self.monitor = MacMonitor.create("monitor", self)
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver = MacDriver.create("driver", self)
            self.sequencer = MacSequencer.create("sequencer", self)

    def connect_phase(self):
        super().connect_phase()
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver.seq_item_port.connect(self.sequencer.seq_item_export)
