from pyuvm import uvm_sequencer
from tb.uvm.common.seq_item import AxilSeqItem


class AxilSequencer(uvm_sequencer):
    def __init__(self, name="AxilSequencer", parent=None):
        super().__init__(name, parent)
