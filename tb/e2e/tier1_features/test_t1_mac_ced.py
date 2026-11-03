"""
test_t1_mac_ced.py
=============================================================================
Tier 1 — Feature 3: Fault-Resilient MAC Operation & CED
Requirement: ORIGINAL_REQUEST § R1, R2
Scope: Verify Modulo-3 Ring-Homomorphic Concurrent Error Detection (CED),
       1-cycle shadow accumulator rollback, and IRQ generation on top_module_axi.
=============================================================================
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles, Timer
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness,
    MacGoldenModel,
    ADDI, SW, LW, LUI, ANDI, BEQ, BNE,
    NOP, HALT
)


@cocotb.test()
async def test_t1_mac_normal_execution(dut):
    """
    TC 3.1: Clean MAC Operation (12 * 7 + 16 = 100).
    Derivation:
      Golden: 12 * 7 = 84; 84 + 16 = 100.
      Modulo-3 residue:
        r_a = 12 % 3 = 0
        r_b = 7 % 3 = 1
        r_c = 16 % 3 = 1
        expected_mod3 = (0 * 1 + 1) % 3 = 1
        actual_mod3 = 100 % 3 = 1 -> MATCH!
      Valid bit asserts, IRQ remains 0.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),       # x1 = 0x80000000 (MAC Base)
        ADDI(2, 0, 12),        # A = 12
        ADDI(3, 0, 7),         # B = 7
        ADDI(4, 0, 16),        # C = 16
        SW(2, 0, 1),           # REG_A = 12
        SW(3, 4, 1),           # REG_B = 7
        SW(4, 8, 1),           # REG_C = 16
        ADDI(5, 0, 1),
        SW(5, 12, 1),          # REG_START = 1
        # Poll status register until done
        LW(6, 20, 1),          # poll status
        ANDI(7, 6, 2),         # check valid bit
        BEQ(7, 0, -8),         # loop if not valid
        LW(8, 16, 1),          # read result (0x10)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(100)

    res = harness.read_reg(8)
    assert res == 100, f"Expected MAC output 100, got {res}"
    assert harness.get_irq() == 0, "IRQ should be 0 during clean execution"
    dut._log.info("PASS: TC 3.1 Clean MAC Operation verified cleanly")


@cocotb.test()
async def test_t1_mac_modulo3_fault_detection(dut):
    """
    TC 3.2: Modulo-3 Concurrent Error Detection under Single Event Upset (SEU).
    Derivation:
      Inject bit-flip on internal product pipeline during computation.
      CED residue check calculates mismatch:
        expected_mod3 != actual_mod3
      Asserts disagreement, fault_detected, and SoC IRQ line.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Trigger MAC via program
    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 10),
        ADDI(3, 0, 5),
        ADDI(4, 0, 20),
        SW(2, 0, 1),           # A = 10
        SW(3, 4, 1),           # B = 5
        SW(4, 8, 1),           # C = 20
        ADDI(5, 0, 1),
        SW(5, 12, 1),          # Start = 1
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    # Wait for computation pipeline to start
    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # Inject bitflip on product
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3)

    # Wait for fault detection
    for _ in range(6):
        await RisingEdge(dut.clk)

    status = harness.read_mac_status()
    assert status["fault_detected"] == 1 or status["sticky_fault"] == 1, (
        f"Expected fault detected in MAC, got {status}"
    )
    assert harness.get_irq() == 1, "SoC IRQ output must assert on arithmetic fault!"
    dut._log.info("PASS: TC 3.2 Modulo-3 Fault Detection verified cleanly")


@cocotb.test()
async def test_t1_mac_shadow_rollback(dut):
    """
    TC 3.3: 1-Cycle Shadow Accumulator State Rollback.
    Derivation:
      Step 1: Compute 5 * 4 + 0 = 20 cleanly -> shadow accumulator updates to 20.
      Step 2: Start second MAC with C=20. Inject fault.
      Verify accumulator reverts to shadow value (20) instead of corrupted value.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    # Step 1: Execute clean MAC
    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 5),
        ADDI(3, 0, 4),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),           # C = 0
        ADDI(5, 0, 1),
        SW(5, 12, 1),          # Start = 1
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        # Step 2: Corrupted MAC
        ADDI(2, 0, 10),
        SW(2, 0, 1),           # A = 10
        SW(5, 12, 1),          # Start = 1
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    # Wait for Step 1 computation to start and complete
    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)
    while int(core.valid.value) == 0:
        await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)

    shadow_val_step1 = int(core.shadow_accumulator.value)
    assert shadow_val_step1 == 20, f"Expected shadow accumulator 20 after Step 1, got {shadow_val_step1}"

    # Wait for Step 2 computation to start
    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # Inject fault on Step 2
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=2)
    await harness.run_cycles(6)

    # Verify rollback and fault asserted
    assert harness.get_irq() == 1 or int(dut.u_secure_mac_axi.status_fault_sticky.value) == 1, "Rollback fault must assert"
    # Accumulator must match shadow value (20)
    accum_val = int(core.out.value)
    assert accum_val == 20, f"Expected accumulator rolled back to 20, got {accum_val}"
    dut._log.info("PASS: TC 3.3 Shadow Accumulator Rollback verified cleanly")


@cocotb.test()
async def test_t1_mac_sticky_fault_and_irq(dut):
    """
    TC 3.4: Sticky Fault Register and Interrupt Line Assertion.
    Derivation:
      Even after transient fault pulse clears, the AXI status register sticky bit
      remains high and keeps IRQ asserted until software acknowledges and clears it.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 6),
        ADDI(3, 0, 6),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=1)
    await harness.run_cycles(10)

    # At this point, transient fault pulse has passed
    status = harness.read_mac_status()
    assert status["irq"] == 1, "IRQ must remain asserted due to sticky fault register"
    if harness.is_axi:
        assert status["sticky_fault"] == 1, "Sticky fault bit must be set in status register"
    dut._log.info("PASS: TC 3.4 Sticky Fault & IRQ persistence verified cleanly")


@cocotb.test()
async def test_t1_mac_post_fault_recovery(dut):
    """
    TC 3.5: Post-Fault Software Recovery Sequence.
    Derivation:
      After IRQ triggers, clearing status register deasserts IRQ,
      and a subsequent clean MAC runs to completion successfully.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    # Step 1: Trigger fault
    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 7),
        ADDI(3, 0, 3),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=4)
    await harness.run_cycles(8)
    assert harness.get_irq() == 1, "IRQ should be asserted"

    # Step 2: Clear sticky fault
    harness.clear_mac_fault()
    await harness.run_cycles(2)
    assert harness.get_irq() == 0, "IRQ should deassert after clearing fault status"

    # Step 3: Run clean calculation: 4 * 5 = 20
    clean_prog = [
        LUI(1, 0x80000),
        ADDI(2, 0, 4),
        ADDI(3, 0, 5),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        HALT,
    ]
    harness.load_program(clean_prog)
    await harness.reset(cycles=2)
    await harness.run_cycles(50)

    assert harness.get_irq() == 0, "IRQ must remain 0 on subsequent clean MAC"
    final_accum = int(core.out.value)
    assert final_accum == 20, f"Expected final accumulator 20, got {final_accum}"
    dut._log.info("PASS: TC 3.5 Post-Fault Software Recovery verified cleanly")
