"""
Bus Functional Model (BFM), Driver, Scoreboard, and Timeout Utilities for Cocotb Testbenches.
Provides:
1. wait_for_signal: Bounded signal polling helper preventing simulation hangs.
2. wait_for_predicate: Bounded condition polling helper.
3. to_signed, to_unsigned: Two's complement integer conversions.
4. AxiLiteMasterBFM: Centralized BFM for AXI4-Lite Master transactions with timeout guards.
5. SoCDriver: High-level transactions for CPU IMEM loading, DMEM access, and MMIO register polling.
6. MacGoldenModel: Pure Python reference model for Modulo-3 Residue Check & State Rollback.
7. TransactionScoreboard: Asynchronous queue-based transaction comparison.
"""

from collections import deque
import cocotb
from cocotb.triggers import RisingEdge, FallingEdge, Timer, ClockCycles


async def wait_for_signal(sig, value=1, timeout_cycles: int = 1000, clk=None, delta_delay_ns: float = 1.0):
    """
    Wait for a signal to equal a target value within a timeout cycle limit.
    Checks current value first, then advances clock and waits delta_delay_ns settling time before re-checking.
    Raises TimeoutError if condition is not met within timeout_cycles.
    """
    try:
        if int(sig.value) == value:
            return
    except (ValueError, TypeError):
        pass

    for _ in range(timeout_cycles):
        if clk is not None:
            await RisingEdge(clk)
            if delta_delay_ns > 0:
                await Timer(delta_delay_ns, unit="ns")
        else:
            await Timer(1, unit="ns")
        try:
            val = int(sig.value)
            if val == value:
                return
        except (ValueError, TypeError):
            pass
    name = getattr(sig, "_name", getattr(sig, "_path", "signal"))
    raise TimeoutError(f"Signal {name} did not assert {value} within {timeout_cycles} cycles/steps!")


async def wait_for_predicate(predicate, timeout_cycles: int = 1000, clk=None, msg: str = "Condition not met"):
    """
    Wait until predicate() evaluates to True within timeout_cycles.
    Checks immediate condition first, then advances clock.
    Raises TimeoutError if condition is not met within timeout_cycles.
    """
    if predicate():
        return
    for _ in range(timeout_cycles):
        if clk is not None:
            await RisingEdge(clk)
        else:
            await Timer(1, unit="ns")
        if predicate():
            return
    raise TimeoutError(f"{msg} within {timeout_cycles} cycles/steps!")


def to_signed(val: int, bits: int = 32) -> int:
    """Convert integer to signed 2's complement representation."""
    mask = (1 << bits) - 1
    val = val & mask
    if val >= (1 << (bits - 1)):
        return val - (1 << bits)
    return val


def to_unsigned(val: int, bits: int = 32) -> int:
    """Convert signed integer to unsigned bit vector."""
    mask = (1 << bits) - 1
    return val & mask


class AxiLiteMasterBFM:
    """
    Centralized Bus Functional Model for AXI4-Lite Master transactions.
    Harden with bounded timeouts on all handshakes to prevent deadlocks.
    """

    def __init__(self, dut, aclk=None, aresetn=None):
        self.dut = dut
        self.log = dut._log
        self.aclk = aclk if aclk is not None else getattr(dut, "aclk", getattr(dut, "clk", None))
        self.aresetn = aresetn if aresetn is not None else getattr(dut, "aresetn", getattr(dut, "rst_n", None))

    async def reset(self, cycles: int = 5):
        """Active-low reset sequence."""
        self.aresetn.value = 0
        self.dut.s_axi_awvalid.value = 0
        self.dut.s_axi_awaddr.value = 0
        self.dut.s_axi_awprot.value = 0
        self.dut.s_axi_wvalid.value = 0
        self.dut.s_axi_wdata.value = 0
        self.dut.s_axi_wstrb.value = 0
        self.dut.s_axi_bready.value = 0
        self.dut.s_axi_arvalid.value = 0
        self.dut.s_axi_araddr.value = 0
        self.dut.s_axi_arprot.value = 0
        self.dut.s_axi_rready.value = 0

        for _ in range(cycles):
            await RisingEdge(self.aclk)
        self.aresetn.value = 1
        await RisingEdge(self.aclk)
        self.log.info("[AXI BFM] System Reset released successfully.")

    async def write(self, addr: int, data: int, wstrb: int = 0xF, expect_error: bool = False, timeout_cycles: int = 1000) -> int:
        """Execute single 32-bit AXI4-Lite Write transaction with bounded timeout."""
        await RisingEdge(self.aclk)
        self.dut.s_axi_awaddr.value = addr & 0xFFFFFFFF
        self.dut.s_axi_awprot.value = 0
        self.dut.s_axi_awvalid.value = 1

        self.dut.s_axi_wdata.value = data & 0xFFFFFFFF
        self.dut.s_axi_wstrb.value = wstrb
        self.dut.s_axi_wvalid.value = 1

        aw_done = False
        w_done = False

        # Bounded wait for AWREADY and WREADY
        for _ in range(timeout_cycles):
            await RisingEdge(self.aclk)
            if not aw_done and int(self.dut.s_axi_awready.value) == 1:
                aw_done = True
                self.dut.s_axi_awvalid.value = 0
            if not w_done and int(self.dut.s_axi_wready.value) == 1:
                w_done = True
                self.dut.s_axi_wvalid.value = 0
            if aw_done and w_done:
                break
        else:
            raise TimeoutError(f"AXI Write to 0x{addr:08x} timed out waiting for AWREADY/WREADY within {timeout_cycles} cycles!")

        # Wait for BVALID and send BREADY
        self.dut.s_axi_bready.value = 1
        await wait_for_signal(self.dut.s_axi_bvalid, value=1, timeout_cycles=timeout_cycles, clk=self.aclk)

        bresp = int(self.dut.s_axi_bresp.value)
        await RisingEdge(self.aclk)
        self.dut.s_axi_bready.value = 0
        if not expect_error:
            assert bresp == 0, f"AXI Write to 0x{addr:08x} returned unexpected error ({bresp})"
        else:
            assert bresp != 0, f"AXI Write to 0x{addr:08x} expected error, but got OKAY"
        return bresp

    async def read(self, addr: int, expect_error: bool = False, timeout_cycles: int = 1000) -> int:
        """Execute single 32-bit AXI4-Lite Read transaction with bounded timeout."""
        await RisingEdge(self.aclk)
        self.dut.s_axi_araddr.value = addr & 0xFFFFFFFF
        self.dut.s_axi_arprot.value = 0
        self.dut.s_axi_arvalid.value = 1

        await wait_for_signal(self.dut.s_axi_arready, value=1, timeout_cycles=timeout_cycles, clk=self.aclk)

        await RisingEdge(self.aclk)
        self.dut.s_axi_arvalid.value = 0
        self.dut.s_axi_rready.value = 1

        await wait_for_signal(self.dut.s_axi_rvalid, value=1, timeout_cycles=timeout_cycles, clk=self.aclk)

        rdata = int(self.dut.s_axi_rdata.value)
        rresp = int(self.dut.s_axi_rresp.value)
        await RisingEdge(self.aclk)
        self.dut.s_axi_rready.value = 0

        if not expect_error:
            assert rresp == 0, f"AXI Read from 0x{addr:08x} returned unexpected error ({rresp})"
        else:
            assert rresp != 0, f"AXI Read from 0x{addr:08x} expected error, but got OKAY"
        return rdata


class SoCDriver:
    """Transaction-level driver for interacting with SoC top module."""

    def __init__(self, dut):
        self.dut = dut
        self.log = dut._log

    async def reset(self, cycles: int = 5):
        """Assert active-low reset synchronously."""
        self.dut.rst_n.value = 0
        for _ in range(cycles):
            await RisingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        await RisingEdge(self.dut.clk)
        self.log.info("[BFM] SoC Reset asserted and released cleanly")

    def load_imem_words(self, words: list[int]):
        """Direct backdoor initialization of Instruction Memory."""
        for i, word in enumerate(words):
            self.dut.u_cpu.u_imem.RAM[i].value = word & 0xFFFFFFFF
        self.log.info(f"[BFM] Backdoor loaded {len(words)} instructions into IMEM")

    def read_dmem_word(self, word_addr: int) -> int:
        """Backdoor read from Data Memory RAM."""
        return int(self.dut.u_dmem.RAM[word_addr].value)

    def write_dmem_word(self, word_addr: int, value: int):
        """Backdoor write to Data Memory RAM."""
        self.dut.u_dmem.RAM[word_addr].value = value & 0xFFFFFFFF

    def read_reg(self, reg_idx: int) -> int:
        """Read CPU register value."""
        return int(self.dut.u_cpu.u_regfile.registers[reg_idx].value)


class MacGoldenModel:
    """Independent Python Reference Model for Secure MAC with Modulo-3 Residue Check."""

    def __init__(self):
        self.shadow_acc = 0
        self.history = []

    def compute(self, a: int, b: int, c: int, fault_injected: bool = False) -> tuple[int, bool, bool]:
        """
        Compute expected result.
        Returns: (expected_out, expected_fault_detected, expected_rollback)
        """
        golden_product = a * b
        golden_accum = golden_product + c

        # Modulo 3 residue check
        r_a = (a % 3 + 3) % 3
        r_b = (b % 3 + 3) % 3
        r_c = (c % 3 + 3) % 3

        r_ab = (r_a * r_b) % 3
        expected_mod3 = (r_ab + r_c) % 3
        actual_mod3 = (golden_accum % 3 + 3) % 3

        if fault_injected:
            # Fault detected -> Rollback to shadow
            return self.shadow_acc, True, True
        else:
            self.shadow_acc = golden_accum
            return golden_accum, False, False


class TransactionScoreboard:
    """Scoreboard to verify DUT transactions asynchronously."""

    def __init__(self, log):
        self.log = log
        self.expected_queue = deque()
        self.match_count = 0
        self.mismatch_count = 0

    def add_expected(self, expected_item):
        self.expected_queue.append(expected_item)

    def check_actual(self, actual_item, test_name: str = ""):
        if not self.expected_queue:
            self.log.error(f"[Scoreboard] Unexpected item received: {actual_item}")
            self.mismatch_count += 1
            return False

        expected_item = self.expected_queue.popleft()
        if actual_item == expected_item:
            self.match_count += 1
            return True
        else:
            self.log.error(f"[Scoreboard MISMATCH] {test_name}: Expected {expected_item}, Got {actual_item}")
            self.mismatch_count += 1
            return False

    def report(self) -> bool:
        self.log.info(f"[Scoreboard Summary] Matches: {self.match_count}, Mismatches: {self.mismatch_count}")
        return self.mismatch_count == 0 and len(self.expected_queue) == 0
