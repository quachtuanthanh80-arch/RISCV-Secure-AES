"""
Common PyUVM Sequence Items for MAC, AXI4-Lite, and Fault Injection.
"""

from pyuvm import uvm_sequence_item


class MacSeqItem(uvm_sequence_item):
    """Sequence item for native MAC interface."""

    def __init__(
        self,
        name="MacSeqItem",
        a: int = 0,
        b: int = 0,
        c: int = 0,
        start: bool = True,
        context_reset: bool = False,
        alpha_sel: bool = True,
        cfg_threshold: int = 0
    ):
        super().__init__(name)
        self.a = a
        self.b = b
        self.c = c
        self.start = start
        self.context_reset = context_reset
        self.alpha_sel = alpha_sel
        self.cfg_threshold = cfg_threshold

        # Captured outputs from DUT
        self.out = 0
        self.fault_detected = False
        self.valid = False
        self.rollback = False

    def __str__(self):
        return (
            f"MacSeqItem(a={self.a}, b={self.b}, c={self.c}, start={self.start}, "
            f"out={self.out}, fd={self.fault_detected}, rb={self.rollback})"
        )


class AxilSeqItem(uvm_sequence_item):
    """Sequence item for AXI4-Lite bus transactions."""

    def __init__(
        self,
        name="AxilSeqItem",
        addr: int = 0,
        data: int = 0,
        is_write: bool = True,
        wstrb: int = 0xF,
        delay: int = 0
    ):
        super().__init__(name)
        self.addr = addr
        self.data = data
        self.is_write = is_write
        self.wstrb = wstrb
        self.delay = delay
        self.resp = 0  # 00: OKAY, 01: EXOKAY, 10: SLVERR, 11: DECERR

    def __str__(self):
        op = "WRITE" if self.is_write else "READ"
        return f"AxilSeqItem({op} addr=0x{self.addr:08x}, data=0x{self.data:08x}, resp={self.resp})"


class FaultSeqItem(uvm_sequence_item):
    """Sequence item for fault injection campaigns."""

    def __init__(
        self,
        name="FaultSeqItem",
        fault_type: str = "seu",  # "seu", "stuck_at", "mbu", "glitch"
        target_signal: str = "reg_a",
        bit_idx: int = 0,
        duration_cycles: int = 1
    ):
        super().__init__(name)
        self.fault_type = fault_type
        self.target_signal = target_signal
        self.bit_idx = bit_idx
        self.duration_cycles = duration_cycles
        self.applied = False

    def __str__(self):
        return f"FaultSeqItem({self.fault_type} target={self.target_signal}[{self.bit_idx}], dur={self.duration_cycles})"
