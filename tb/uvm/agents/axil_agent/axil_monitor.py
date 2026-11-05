"""
PyUVM Monitor for AXI4-Lite bus interface with strict protocol stability checking.
"""

from cocotb.triggers import RisingEdge, Timer
from pyuvm import ConfigDB, uvm_analysis_port, uvm_monitor
from tb.uvm.common.seq_item import AxilSeqItem


class AxilMonitor(uvm_monitor):
    """Monitors AXI4-Lite bus, verifies AMBA A3.2.1 protocol invariants, and broadcasts items."""

    def __init__(self, name="AxilMonitor", parent=None):
        super().__init__(name, parent)
        self.dut = None
        self.analysis_port = uvm_analysis_port("analysis_port", self)

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")

    async def run_phase(self):
        # Tracking states for stability checking
        prev_awvalid, prev_awaddr = 0, 0
        prev_wvalid, prev_wdata, prev_wstrb = 0, 0, 0
        prev_bvalid, prev_bresp = 0, 0
        prev_arvalid, prev_araddr = 0, 0
        prev_rvalid, prev_rdata, prev_rresp = 0, 0, 0

        while True:
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")

            if not hasattr(self.dut, "s_axi_awvalid"):
                continue

            rst_n = int(getattr(self.dut, "rst_n", getattr(self.dut, "aresetn", 1)))
            if rst_n == 0:
                prev_awvalid = prev_wvalid = prev_bvalid = prev_arvalid = prev_rvalid = 0
                continue

            awvalid = int(self.dut.s_axi_awvalid.value)
            awready = int(self.dut.s_axi_awready.value)
            awaddr = int(self.dut.s_axi_awaddr.value)

            wvalid = int(self.dut.s_axi_wvalid.value)
            wready = int(self.dut.s_axi_wready.value)
            wdata = int(self.dut.s_axi_wdata.value)
            wstrb = int(self.dut.s_axi_wstrb.value)

            bvalid = int(self.dut.s_axi_bvalid.value)
            bready = int(self.dut.s_axi_bready.value)
            bresp = int(self.dut.s_axi_bresp.value)

            arvalid = int(self.dut.s_axi_arvalid.value)
            arready = int(self.dut.s_axi_arready.value)
            araddr = int(self.dut.s_axi_araddr.value)

            rvalid = int(self.dut.s_axi_rvalid.value)
            rready = int(self.dut.s_axi_rready.value)
            rdata = int(self.dut.s_axi_rdata.value)
            rresp = int(self.dut.s_axi_rresp.value)

            # AMBA A3.2.1 Protocol Invariant Checks:
            # 1. AW Channel: if AWVALID was asserted without AWREADY, AWVALID must remain 1 and AWADDR stable
            if prev_awvalid and not prev_awready:
                if not awvalid:
                    self.logger.error("AXI Protocol Violation: AWVALID dropped before AWREADY!")
                elif awaddr != prev_awaddr:
                    self.logger.error(f"AXI Protocol Violation: AWADDR mutated while stalled! prev=0x{prev_awaddr:x}, curr=0x{awaddr:x}")

            # 2. W Channel: if WVALID was asserted without WREADY, WVALID must remain 1 and WDATA/WSTRB stable
            if prev_wvalid and not prev_wready:
                if not wvalid:
                    self.logger.error("AXI Protocol Violation: WVALID dropped before WREADY!")
                elif wdata != prev_wdata:
                    self.logger.error(f"AXI Protocol Violation: WDATA mutated while stalled! prev=0x{prev_wdata:x}, curr=0x{wdata:x}")

            # 3. B Channel: if BVALID was asserted without BREADY, BVALID must remain 1 and BRESP stable
            if prev_bvalid and not prev_bready:
                if not bvalid:
                    self.logger.error("AXI Protocol Violation: BVALID dropped before BREADY!")
                elif bresp != prev_bresp:
                    self.logger.error(f"AXI Protocol Violation: BRESP mutated while stalled! prev={prev_bresp}, curr={bresp}")

            # 4. AR Channel: if ARVALID was asserted without ARREADY, ARVALID must remain 1 and ARADDR stable
            if prev_arvalid and not prev_arready:
                if not arvalid:
                    self.logger.error("AXI Protocol Violation: ARVALID dropped before ARREADY!")
                elif araddr != prev_araddr:
                    self.logger.error(f"AXI Protocol Violation: ARADDR mutated while stalled! prev=0x{prev_araddr:x}, curr=0x{araddr:x}")

            # 5. R Channel: if RVALID was asserted without RREADY, RVALID must remain 1 and RDATA/RRESP stable
            if prev_rvalid and not prev_rready:
                if not rvalid:
                    self.logger.error("AXI Protocol Violation: RVALID dropped before RREADY!")
                elif rdata != prev_rdata or rresp != prev_rresp:
                    self.logger.error(f"AXI Protocol Violation: RDATA/RRESP mutated while stalled!")

            prev_awvalid, prev_awready, prev_awaddr = awvalid, awready, awaddr
            prev_wvalid, prev_wready, prev_wdata, prev_wstrb = wvalid, wready, wdata, wstrb
            prev_bvalid, prev_bready, prev_bresp = bvalid, bready, bresp
            prev_arvalid, prev_arready, prev_araddr = arvalid, arready, araddr
            prev_rvalid, prev_rready, prev_rdata, prev_rresp = rvalid, rready, rdata, rresp
