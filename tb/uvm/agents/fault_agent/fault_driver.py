"""
PyUVM Fault Injection Driver (SEU, Stuck-At Force/Release, Glitch, MBU).
Every injection event is recorded with cycle, target signal, and bit pattern.
"""

from typing import Any, Dict, List
import cocotb
from cocotb.handle import Force, Release
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from pyuvm import ConfigDB, uvm_driver
from tb.uvm.common.seq_item import FaultSeqItem


class FaultDriver(uvm_driver):
    """Executes hardware fault injection campaigns and maintains audit history."""

    def __init__(self, name="FaultDriver", parent=None):
        super().__init__(name, parent)
        self.dut = None
        self.injection_log: List[Dict[str, Any]] = []

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")

    async def inject_fault(self, item: FaultSeqItem):
        if not hasattr(self.dut, item.target_signal):
            self.logger.warning(f"Target signal {item.target_signal} not found in DUT hierarchy.")
            return

        sig = getattr(self.dut, item.target_signal)
        val = int(sig.value)

        # Record injection event
        record = {
            "target": item.target_signal,
            "type": item.fault_type,
            "bit": item.bit_idx,
            "duration": item.duration_cycles,
            "pre_val": hex(val),
        }

        if item.fault_type == "seu":
            # Transient single-bit flip (1 cycle)
            corrupted = val ^ (1 << item.bit_idx)
            sig.value = Force(corrupted)
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            sig.value = Release()
        elif item.fault_type == "stuck_at":
            # Stuck-at force across duration
            corrupted = val ^ (1 << item.bit_idx)
            sig.value = Force(corrupted)
            for _ in range(item.duration_cycles):
                await RisingEdge(self.dut.clk)
            sig.value = Release()
        elif item.fault_type == "mbu":
            # Multi-bit upset (adjacent 2 bits)
            corrupted = val ^ (1 << item.bit_idx) ^ (1 << (item.bit_idx + 1))
            sig.value = Force(corrupted)
            await RisingEdge(self.dut.clk)
            await Timer(1, unit="ns")
            sig.value = Release()
        elif item.fault_type == "glitch":
            # Sub-cycle combinational glitch
            corrupted = val ^ (1 << item.bit_idx)
            sig.value = Force(corrupted)
            await Timer(2, unit="ns")
            sig.value = Release()

        record["post_val"] = hex(int(sig.value))
        self.injection_log.append(record)
        item.applied = True
        self.logger.info(f"Injected {item.fault_type} on {item.target_signal}[{item.bit_idx}].")

    async def run_phase(self):
        while True:
            item: FaultSeqItem = await self.seq_item_port.get_next_item()
            await self.inject_fault(item)
            self.seq_item_port.item_done()
