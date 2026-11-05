"""
PyUVM Fault Agent.
"""

from pyuvm import uvm_active_passive_enum, uvm_agent
from .fault_driver import FaultDriver
from .fault_sequencer import FaultSequencer


class FaultAgent(uvm_agent):
    def __init__(self, name="FaultAgent", parent=None):
        super().__init__(name, parent)
        self.driver = None
        self.sequencer = None

    def build_phase(self):
        super().build_phase()
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver = FaultDriver.create("driver", self)
            self.sequencer = FaultSequencer.create("sequencer", self)

    def connect_phase(self):
        super().connect_phase()
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver.seq_item_port.connect(self.sequencer.seq_item_export)
