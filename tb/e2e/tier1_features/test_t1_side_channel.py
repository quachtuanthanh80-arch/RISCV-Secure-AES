"""
test_t1_side_channel.py
=============================================================================
Tier 1 — Feature 6: Side-Channel Timing & Power Uniformity
Requirement: ORIGINAL_REQUEST § R2
Scope: Verify constant-cycle MAC computation latency, branch timing behavior,
       operand masking identity, and TVLA statistical evaluation.
=============================================================================
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness,
    TVLAEvaluator,
    ADDI, SW, LW, LUI,
    NOP, HALT
)


@cocotb.test()
async def test_t1_sc_mac_constant_cycle_latency(dut):
    """
    TC 6.1: Secure MAC Constant-Time Latency Invariance.
    Derivation:
      To prevent timing side-channel attacks, the hardware MAC multiplier pipeline
      must execute in an identical number of clock cycles (3 cycles) for:
      1. Zero operands: 0 * 0 + 0
      2. Small operands: 2 * 3 + 1
      3. Extreme operands: 127 * -128 + 1000
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    test_vectors = [
        (0, 0, 0),
        (2, 3, 1),
        (127, -128, 1000),
    ]

    for idx, (a, b, c) in enumerate(test_vectors):
        program = [
            LUI(1, 0x80000),
            ADDI(2, 0, a),
            ADDI(3, 0, b),
            ADDI(4, 0, c & 0xFFF),
            SW(2, 0, 1),
            SW(3, 4, 1),
            SW(4, 8, 1),
            ADDI(5, 0, 1),
            SW(5, 12, 1),
            HALT,
        ]
        harness.load_program(program)
        await harness.reset(cycles=2)

        # Wait until start pulses with bounded timeout (fixes TB-23)
        timeout = 100
        while int(core.valid_d1.value) == 0 and timeout > 0:
            await RisingEdge(dut.clk)
            timeout -= 1
        if timeout == 0:
            raise TimeoutError("Timed out waiting for core.valid_d1 pulse!")

        # Measure elapsed cycles until valid asserts
        cycles = 0
        while int(core.valid.value) == 0 and cycles < 10:
            await RisingEdge(dut.clk)
            cycles += 1

        dut._log.info(f"Vector {idx} (A={a}, B={b}, C={c}) took {cycles} cycles to complete")
        assert cycles == 3, f"Constant-time violation! Expected 3 pipeline latency cycles, got {cycles}"

    dut._log.info("PASS: TC 6.1 Constant-Time MAC Execution verified cleanly")


@cocotb.test()
async def test_t1_sc_cpu_branch_latency_evaluation(dut):
    """
    TC 6.2: CPU Branch Execution Cycle Monitoring.
    Derivation:
      Evaluate execution cycles for taken vs not-taken branch conditions
      to establish timing side-channel profile of CPU hazard unit.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Case 1: Branch Not Taken (fall-through)
    prog_not_taken = [
        ADDI(1, 0, 10),
        ADDI(2, 0, 20),
        # BEQ x1, x2, +8 (not taken)
        0x00208463,
        ADDI(3, 0, 1),
        HALT,
    ]
    harness.load_program(prog_not_taken)
    await harness.reset(cycles=2)
    cycles_not_taken = await harness.run_until_halt_or_timeout(max_cycles=30)

    # Case 2: Branch Taken
    prog_taken = [
        ADDI(1, 0, 10),
        ADDI(2, 0, 10),
        # BEQ x1, x2, +8 (taken)
        0x00208463,
        ADDI(3, 0, 99),
        ADDI(3, 0, 1),
        HALT,
    ]
    harness.load_program(prog_taken)
    await harness.reset(cycles=2)
    cycles_taken = await harness.run_until_halt_or_timeout(max_cycles=30)

    dut._log.info(f"Branch Not Taken: {cycles_not_taken} cycles, Branch Taken: {cycles_taken} cycles")
    assert abs(cycles_not_taken - cycles_taken) <= 4, "Branch cycle variance must be bounded!"
    dut._log.info("PASS: TC 6.2 CPU Branch Latency Evaluation verified cleanly")

