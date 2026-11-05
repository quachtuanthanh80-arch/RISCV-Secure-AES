"""
PyUVM Driver for AXI4-Lite bus interface with independent channel randomized delays.
"""

import random
import cocotb
from cocotb.triggers import Combine, FallingEdge, RisingEdge, Timer
from pyuvm import ConfigDB, uvm_driver
from tb.uvm.common.seq_item import AxilSeqItem


class AxilDriver(uvm_driver):
    """AXI4-Lite Master Driver supporting independent concurrent channels and randomized delays."""

    def __init__(self, name="AxilDriver", parent=None):
        super().__init__(name, parent)
        self.dut = None
        self.rng = random.Random(42)
        self.max_delay = 3
        self.randomize_delays = True

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")
        seed = ConfigDB().get(self, "", "TEST_SEED") or 42
        self.rng.seed(seed + 100)

    async def _channel_delay(self):
        if self.randomize_delays and self.max_delay > 0:
            cycles = self.rng.randint(0, self.max_delay)
            for _ in range(cycles):
                await RisingEdge(self.dut.clk)

    async def _drive_aw(self, addr: int):
        await self._channel_delay()
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_awaddr.value = addr
        self.dut.s_axi_awvalid.value = 1
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            if int(self.dut.s_axi_awready.value) == 1:
                break
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_awvalid.value = 0

    async def _drive_w(self, data: int, strb: int):
        await self._channel_delay()
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_wdata.value = data
        self.dut.s_axi_wstrb.value = strb
        self.dut.s_axi_wvalid.value = 1
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            if int(self.dut.s_axi_wready.value) == 1:
                break
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_wvalid.value = 0

    async def _await_b(self) -> int:
        await self._channel_delay()
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_bready.value = 1
        bresp = 0
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            if int(self.dut.s_axi_bvalid.value) == 1:
                bresp = int(self.dut.s_axi_bresp.value)
                break
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_bready.value = 0
        return bresp

    async def _drive_ar(self, addr: int):
        await self._channel_delay()
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_araddr.value = addr
        self.dut.s_axi_arvalid.value = 1
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            if int(self.dut.s_axi_arready.value) == 1:
                break
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_arvalid.value = 0

    async def _await_r(self) -> (int, int):
        await self._channel_delay()
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_rready.value = 1
        rdata = 0
        rresp = 0
        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            if int(self.dut.s_axi_rvalid.value) == 1:
                rdata = int(self.dut.s_axi_rdata.value)
                rresp = int(self.dut.s_axi_rresp.value)
                break
        await FallingEdge(self.dut.clk)
        self.dut.s_axi_rready.value = 0
        return rdata, rresp

    async def run_phase(self):
        while True:
            item: AxilSeqItem = await self.seq_item_port.get_next_item()

            if item.is_write:
                # Concurrent AW and W driving
                await Combine(self._drive_aw(item.addr), self._drive_w(item.data, item.wstrb))
                item.resp = await self._await_b()
            else:
                await self._drive_ar(item.addr)
                item.data, item.resp = await self._await_r()

            self.seq_item_port.item_done()
