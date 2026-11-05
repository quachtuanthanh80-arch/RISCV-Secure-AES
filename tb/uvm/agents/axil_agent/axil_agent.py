"""
PyUVM Agent for AXI4-Lite interface.
"""

from pyuvm import uvm_active_passive_enum, uvm_agent
from .axil_driver import AxilDriver
from .axil_monitor import AxilMonitor
from .axil_sequencer import AxilSequencer


class AxilAgent(uvm_agent):
    def __init__(self, name="AxilAgent", parent=None):
        super().__init__(name, parent)
        self.driver = None
        self.monitor = None
        self.sequencer = None

    def build_phase(self):
        super().build_phase()
        self.monitor = AxilMonitor.create("monitor", self)
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver = AxilDriver.create("driver", self)
            self.sequencer = AxilSequencer.create("sequencer", self)

    def connect_phase(self):
        super().connect_phase()
        if self.get_is_active() == uvm_active_passive_enum.UVM_ACTIVE:
            self.driver.seq_item_port.connect(self.sequencer.seq_item_export)
