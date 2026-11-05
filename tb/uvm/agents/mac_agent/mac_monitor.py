"""
PyUVM Monitor for Secure MAC hardware interface.
"""

from collections import deque
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from pyuvm import ConfigDB, uvm_analysis_port, uvm_monitor
from tb.uvm.common.seq_item import MacSeqItem


def to_signed(val, bits):
    """Convert integer to signed 2's complement representation."""
    mask = (1 << bits) - 1
    v = int(val) & mask
    if v >= (1 << (bits - 1)):
        return v - (1 << bits)
    return v


class MacMonitor(uvm_monitor):
    """Monitors inputs and outputs of the secure_mac DUT."""

    def __init__(self, name="MacMonitor", parent=None):
        super().__init__(name, parent)
        self.dut = None
        self.analysis_port = uvm_analysis_port("analysis_port", self)
        self.pending_ops = deque()

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")

    async def run_phase(self):
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")  # Let NBA updates settle

            # 1. Sample inputs on start pulse
            if int(self.dut.rst_n.value) == 1 and int(self.dut.start.value) == 1:
                a_val = to_signed(int(self.dut.a.value), 8)
                b_val = to_signed(int(self.dut.b.value), 8)
                c_val = to_signed(int(self.dut.c.value), 32)
                self.pending_ops.append((a_val, b_val, c_val))

            # 2. Sample outputs when valid is asserted
            if int(self.dut.rst_n.value) == 1 and int(self.dut.valid.value) == 1:
                if self.pending_ops:
                    a_in, b_in, c_in = self.pending_ops.popleft()
                else:
                    a_in, b_in, c_in = (0, 0, 0)

                item = MacSeqItem("MonitoredMacItem")
                item.a = a_in
                item.b = b_in
                item.c = c_in
                item.out = to_signed(int(self.dut.out.value), 32)
                item.fault_detected = bool(int(self.dut.fault_detected.value))
                item.rollback = bool(int(self.dut.rollback.value))
                item.valid = True

                self.analysis_port.write(item)
