"""
PyUVM Sequences for AXI4-Lite interface.
"""

from pyuvm import uvm_sequence
from tb.uvm.common.seq_item import AxilSeqItem


class AxilWriteSeq(uvm_sequence):
    """Performs an AXI4-Lite single write transaction."""

    def __init__(self, name="AxilWriteSeq", addr: int = 0, data: int = 0):
        super().__init__(name)
        self.addr = addr
        self.data = data

    async def body(self):
        item = AxilSeqItem("AxilWriteItem", addr=self.addr, data=self.data, is_write=True)
        await self.start_item(item)
        await self.finish_item(item)


class AxilReadSeq(uvm_sequence):
    """Performs an AXI4-Lite single read transaction."""

    def __init__(self, name="AxilReadSeq", addr: int = 0):
        super().__init__(name)
        self.addr = addr
        self.read_data = 0

    async def body(self):
        item = AxilSeqItem("AxilReadItem", addr=self.addr, data=0, is_write=False)
        await self.start_item(item)
        await self.finish_item(item)
        self.read_data = item.data
