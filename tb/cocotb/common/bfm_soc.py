"""
Bus Functional Model (BFM), Driver, Scoreboard, and Timeout Utilities for Cocotb Testbenches.
Provides:
1. wait_for_signal: Bounded signal polling helper preventing simulation hangs and reporting X/Z.
2. wait_for_predicate: Bounded condition polling helper.
3. to_signed, to_unsigned: Two's complement integer conversions.
4. AxiLiteMasterBFM: Centralized BFM for AXI4-Lite Master transactions with independent channel delays,
   response code validation, and timeout guards.
5. SoCDriver: High-level transactions for CPU IMEM loading, DMEM access, and MMIO register polling.
6. MacGoldenModel: Pure Python reference model for Modulo-3 Residue Check & State Rollback.
7. TransactionScoreboard: Asynchronous queue-based transaction comparison.
"""

from collections import deque
import random
import cocotb
from cocotb.triggers import RisingEdge, FallingEdge, Timer, ClockCycles, Combine


# Canonical hardware pipeline latency constant derived from secure_mac.v RTL
SECURE_MAC_LATENCY_CYCLES = 3


async def wait_for_signal(sig, value=1, timeout_cycles: int = 1000, clk=None, delta_delay_ns: float = 1.0):
    """
    Wait for a signal to equal a target value within a timeout cycle limit.
    Checks current value first, then advances clock and waits delta_delay_ns settling time before re-checking.
    Raises TimeoutError with detailed X/Z state diagnostics if condition is not met within timeout_cycles.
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
    raw_str = str(sig.value)
    if any(c in raw_str.lower() for c in ("x", "z", "u")):
        raise TimeoutError(
            f"Signal {name} did not assert {value} within {timeout_cycles} cycles/steps! "
            f"Signal is in unresolved X/Z/U state: '{raw_str}'"
        )
    raise TimeoutError(
        f"Signal {name} did not assert {value} within {timeout_cycles} cycles/steps! (last value was '{raw_str}')"
    )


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
    Supports independent AW and W channel delays, response code validation (OKAY=0, SLVERR=2, DECERR=3),
    and bounded timeouts on all handshakes to prevent deadlocks.
    """

    def __init__(
        self,
        dut,
        aclk=None,
        aresetn=None,
        randomize_delays: bool = False,
        seed: int = None,
        max_delay: int = 3,
    ):
        self.dut = dut
        self.log = dut._log
        self.aclk = aclk if aclk is not None else getattr(dut, "aclk", getattr(dut, "clk", None))
        self.aresetn = aresetn if aresetn is not None else getattr(dut, "aresetn", getattr(dut, "rst_n", None))
        self.randomize_delays = randomize_delays
        self.max_delay = max_delay
        self.rng = random.Random(seed) if seed is not None else random.Random(42)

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

    async def write(
        self,
        addr: int,
        data: int,
        wstrb: int = 0xF,
        awprot: int = 0,
        expect_error: bool = False,
        expected_resp: int = None,
        aw_delay: int = None,
        w_delay: int = None,
        bready_delay: int = None,
        timeout_cycles: int = 1000,
    ) -> int:
        """
        Execute single 32-bit AXI4-Lite Write transaction with independent channel delays
        and bounded timeout.
        """
        if self.randomize_delays:
            aw_d = self.rng.randint(0, self.max_delay) if aw_delay is None else aw_delay
            w_d = self.rng.randint(0, self.max_delay) if w_delay is None else w_delay
            br_d = self.rng.randint(0, self.max_delay) if bready_delay is None else bready_delay
        else:
            aw_d = 0 if aw_delay is None else aw_delay
            w_d = 0 if w_delay is None else w_delay
            br_d = 0 if bready_delay is None else bready_delay

        async def _drive_aw():
            for _ in range(aw_d):
                await RisingEdge(self.aclk)
            self.dut.s_axi_awaddr.value = addr & 0xFFFFFFFF
            self.dut.s_axi_awprot.value = awprot & 0x7
            self.dut.s_axi_awvalid.value = 1
            for _ in range(timeout_cycles):
                await RisingEdge(self.aclk)
                try:
                    if int(self.dut.s_axi_awready.value) == 1:
                        break
                except (ValueError, TypeError):
                    pass
            else:
                raise TimeoutError(f"AXI Write to 0x{addr:08x} timed out waiting for AWREADY within {timeout_cycles} cycles!")
            self.dut.s_axi_awvalid.value = 0

        async def _drive_w():
            for _ in range(w_d):
                await RisingEdge(self.aclk)
            self.dut.s_axi_wdata.value = data & 0xFFFFFFFF
            self.dut.s_axi_wstrb.value = wstrb
            self.dut.s_axi_wvalid.value = 1
            for _ in range(timeout_cycles):
                await RisingEdge(self.aclk)
                try:
                    if int(self.dut.s_axi_wready.value) == 1:
                        break
                except (ValueError, TypeError):
                    pass
            else:
                raise TimeoutError(f"AXI Write to 0x{addr:08x} timed out waiting for WREADY within {timeout_cycles} cycles!")
            self.dut.s_axi_wvalid.value = 0

        # Execute AW and W channels concurrently
        await Combine(
            cocotb.start_soon(_drive_aw()),
            cocotb.start_soon(_drive_w()),
        )

        # B channel handshake
        for _ in range(br_d):
            await RisingEdge(self.aclk)
        self.dut.s_axi_bready.value = 1
        await wait_for_signal(self.dut.s_axi_bvalid, value=1, timeout_cycles=timeout_cycles, clk=self.aclk)

        bresp = int(self.dut.s_axi_bresp.value)
        await RisingEdge(self.aclk)
        self.dut.s_axi_bready.value = 0

        # Validate response code
        if expected_resp is not None:
            assert bresp == expected_resp, f"AXI Write to 0x{addr:08x} expected resp {expected_resp}, got {bresp}"
        elif not expect_error:
            assert bresp == 0, f"AXI Write to 0x{addr:08x} returned unexpected error ({bresp})"
        else:
            assert bresp in (2, 3), f"AXI Write to 0x{addr:08x} expected error response (SLVERR/DECERR), but got OKAY (0)"
        return bresp

    async def read(
        self,
        addr: int,
        expect_error: bool = False,
        expected_resp: int = None,
        ar_delay: int = None,
        rready_delay: int = None,
        timeout_cycles: int = 1000,
    ) -> int:
        """
        Execute single 32-bit AXI4-Lite Read transaction with bounded timeout.
        """
        if self.randomize_delays:
            ar_d = self.rng.randint(0, self.max_delay) if ar_delay is None else ar_delay
            rr_d = self.rng.randint(0, self.max_delay) if rready_delay is None else rready_delay
        else:
            ar_d = 0 if ar_delay is None else ar_delay
            rr_d = 0 if rready_delay is None else rready_delay

        for _ in range(ar_d):
            await RisingEdge(self.aclk)
        self.dut.s_axi_araddr.value = addr & 0xFFFFFFFF
        self.dut.s_axi_arprot.value = 0
        self.dut.s_axi_arvalid.value = 1

        for _ in range(timeout_cycles):
            await RisingEdge(self.aclk)
            try:
                if int(self.dut.s_axi_arready.value) == 1:
                    break
            except (ValueError, TypeError):
                pass
        else:
            raise TimeoutError(f"AXI Read from 0x{addr:08x} timed out waiting for ARREADY within {timeout_cycles} cycles!")
        self.dut.s_axi_arvalid.value = 0

        for _ in range(rr_d):
            await RisingEdge(self.aclk)
        self.dut.s_axi_rready.value = 1

        for _ in range(timeout_cycles):
            await RisingEdge(self.aclk)
            try:
                if int(self.dut.s_axi_rvalid.value) == 1:
                    break
            except (ValueError, TypeError):
                pass
        else:
            raise TimeoutError(f"AXI Read from 0x{addr:08x} timed out waiting for RVALID within {timeout_cycles} cycles!")

        rdata = int(self.dut.s_axi_rdata.value)
        rresp = int(self.dut.s_axi_rresp.value)
        self.dut.s_axi_rready.value = 0

        if expected_resp is not None:
            assert rresp == expected_resp, f"AXI Read from 0x{addr:08x} expected resp {expected_resp}, got {rresp}"
        elif not expect_error:
            assert rresp == 0, f"AXI Read from 0x{addr:08x} returned unexpected error ({rresp})"
        else:
            assert rresp in (2, 3), f"AXI Read from 0x{addr:08x} expected error response (SLVERR/DECERR), but got OKAY (0)"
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

    def __init__(self, in_width: int = 8, out_width: int = 32):
        self.in_width = in_width
        self.out_width = out_width
        self.shadow_acc = 0
        self.history = []

    def compute(
        self,
        a: int,
        b: int,
        c: int,
        fault_injected: bool = False,
        corrupted_product: int = None,
    ) -> tuple[int, bool, bool]:
        """
        Compute expected result.
        Returns: (expected_out, expected_fault_detected, expected_rollback)
        """
        golden_product = a * b
        golden_accum = golden_product + c

        # Modulo 3 residue check arithmetic
        r_a = (a % 3 + 3) % 3
        r_b = (b % 3 + 3) % 3
        r_c = (c % 3 + 3) % 3

        r_ab = (r_a * r_b) % 3
        expected_mod3 = (r_ab + r_c) % 3

        if corrupted_product is not None:
            actual_product = corrupted_product
        elif fault_injected:
            # Deterministic bit flip that produces non-zero mod 3 delta
            actual_product = golden_product ^ 0x01
        else:
            actual_product = golden_product

        actual_accum = actual_product + c
        actual_mod3 = (actual_accum % 3 + 3) % 3

        # Active residue check comparison
        mod3_mismatch = (actual_mod3 != expected_mod3)
        fault_detected = mod3_mismatch or fault_injected

        if fault_detected:
            # Fault detected -> Rollback to shadow accumulator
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
