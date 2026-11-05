from pyuvm import uvm_sequencer
from tb.uvm.common.seq_item import MacSeqItem


class MacSequencer(uvm_sequencer):
    def __init__(self, name="MacSequencer", parent=None):
        super().__init__(name, parent)
