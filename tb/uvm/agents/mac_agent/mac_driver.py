"""
PyUVM Driver for Secure MAC hardware interface.
"""

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from pyuvm import ConfigDB, uvm_driver
from tb.uvm.common.seq_item import MacSeqItem


def to_unsigned(val, bits):
    """Convert signed integer to unsigned bit representation."""
    mask = (1 << bits) - 1
    return int(val) & mask


class MacDriver(uvm_driver):
    """Drives stimuli to the secure_mac DUT."""

    def __init__(self, name="MacDriver", parent=None):
        super().__init__(name, parent)
        self.dut = None

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")

    async def reset_dut(self):
        """Applies asynchronous reset sync-deassert."""
        self.dut.rst_n.value = 0
        self.dut.test_mode.value = 0
        self.dut.a.value = 0
        self.dut.b.value = 0
        self.dut.c.value = 0
        self.dut.start.value = 0
        self.dut.context_reset.value = 0
        self.dut.alpha_sel.value = 1
        self.dut.cfg_anomaly_threshold.value = 0

        for _ in range(5):
            await RisingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        await RisingEdge(self.dut.clk)

    async def run_phase(self):
        await self.reset_dut()

        while True:
            item: MacSeqItem = await self.seq_item_port.get_next_item()

            await FallingEdge(self.dut.clk)
            self.dut.a.value = to_unsigned(item.a, 8)
            self.dut.b.value = to_unsigned(item.b, 8)
            self.dut.c.value = to_unsigned(item.c, 32)
            self.dut.start.value = 1 if item.start else 0
            self.dut.context_reset.value = 1 if item.context_reset else 0
            self.dut.alpha_sel.value = 1 if item.alpha_sel else 0
            self.dut.cfg_anomaly_threshold.value = to_unsigned(item.cfg_threshold, 32)

            await RisingEdge(self.dut.clk)
            # Deassert start after 1 clock cycle pulse
            await FallingEdge(self.dut.clk)
            self.dut.start.value = 0
            self.dut.context_reset.value = 0

            self.seq_item_port.item_done()
