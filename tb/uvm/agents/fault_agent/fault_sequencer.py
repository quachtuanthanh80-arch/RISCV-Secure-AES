from pyuvm import uvm_sequencer
from tb.uvm.common.seq_item import FaultSeqItem


class FaultSequencer(uvm_sequencer):
    def __init__(self, name="FaultSequencer", parent=None):
        super().__init__(name, parent)
