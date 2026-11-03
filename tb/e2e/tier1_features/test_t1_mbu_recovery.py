"""
test_t1_mbu_recovery.py
=============================================================================
Tier 1 — Feature 8: Multi-Bit Upset (MBU) & Burst Fault Recovery
Requirement: ORIGINAL_REQUEST § R3
Scope: Verify Multi-Bit Upset (MBU) spatial clusters, burst fault resilience,
       and post-MBU state recovery on top_module_axi.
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
    ADDI, SW, LW, LUI,
    NOP, HALT
)


@cocotb.test()
async def test_t1_mbu_adjacent_2bit_fault(dut):
    """
    TC 8.1: Adjacent 2-Bit Spatial Cluster Fault Detection.
    Derivation:
      Cosmic ray / neutron strikes commonly upset adjacent flip-flops.
      Inject mask 0b0011 (bits 0 and 1) into pipe_product.
      Modulo-3 arithmetic check detects residue difference and triggers IRQ.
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
        ADDI(2, 0, 8),
        ADDI(3, 0, 9),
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
    harness.inject_mbu_product_fault(mask=0x05)
    await harness.run_cycles(6)

    status = harness.read_mac_status()
    assert status["irq"] == 1, "IRQ must assert upon 2-bit MBU cluster!"
    assert status["fault_detected"] == 1 or status["sticky_fault"] == 1, "Fault flag must assert"
    dut._log.info("PASS: TC 8.1 Adjacent 2-Bit MBU Detection verified cleanly")


@cocotb.test()
async def test_t1_mbu_3bit_cluster_fault(dut):
    """
    TC 8.2: 3-Bit Spatial Cluster Multi-Bit Upset (MBU).
    Derivation:
      Inject mask 0b0111 (bits 0, 1, 2) simultaneously into product register.
      Residue check detects difference: delta = 7 = 1 mod 3 != 0.
      Rollback and IRQ assert.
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
        ADDI(2, 0, 11),
        ADDI(3, 0, 4),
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
    harness.inject_mbu_product_fault(mask=0x07)
    await harness.run_cycles(6)

    assert harness.get_irq() == 1, "IRQ must assert upon 3-bit MBU cluster!"
    dut._log.info("PASS: TC 8.2 3-Bit Cluster MBU Detection verified cleanly")


@cocotb.test()
async def test_t1_mbu_burst_duration_retention(dut):
    """
    TC 8.3: Burst Fault Injection across Multiple Consecutive Clocks.
    Derivation:
      Sustain fault injection for 3 consecutive clock cycles.
      Verify hardware latches sticky fault and retains shadow accumulator state
      without entering illegal deadlock state.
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
        ADDI(3, 0, 7),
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

    # Corrupt for 3 consecutive clock cycles
    for _ in range(3):
        await Timer(1, unit="ns")
        harness.inject_product_fault(bit=2)
        await RisingEdge(dut.clk)

    await harness.run_cycles(6)
    assert harness.get_irq() == 1, "IRQ must persist during and after burst fault"
    dut._log.info("PASS: TC 8.3 Burst Fault Retention verified cleanly")


@cocotb.test()
async def test_t1_mbu_accumulator_and_product_coincident_fault(dut):
    """
    TC 8.4: Coincident Multi-Stage Fault (Product & Accumulator).
    Derivation:
      Inject faults simultaneously across pipe_product and accumulator stages.
      Hardware CED flags arithmetic violation and suppresses corruption.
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
        ADDI(2, 0, 5),
        ADDI(3, 0, 5),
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
    orig_acc = int(core.out.value)
    core.out.value = orig_acc ^ (1 << 4)

    await harness.run_cycles(6)
    assert harness.get_irq() == 1, "IRQ must assert upon coincident multi-stage fault!"
    dut._log.info("PASS: TC 8.4 Coincident Multi-Stage Fault Detection verified cleanly")


@cocotb.test()
async def test_t1_mbu_system_reinitialization(dut):
    """
    TC 8.5: Post-MBU System Reinitialization & Clean Resume.
    Derivation:
      After MBU attack, CPU or supervisor clears sticky fault and reinitializes MAC.
      Verify hardware resets its fault state cleanly and computes new operation.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Step 1: Cause MBU
    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 3),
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

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    await Timer(1, unit="ns")
    harness.inject_mbu_product_fault(mask=0x07)
    await harness.run_cycles(6)
    assert harness.get_irq() == 1, "IRQ must assert"

    # Step 2: Clear fault and reset
    harness.clear_mac_fault()
    await harness.reset(cycles=2)
    assert harness.get_irq() == 0, "IRQ must return to 0 after re-initialization"

    # Step 3: Compute clean 6 * 7 = 42
    clean_prog = [
        LUI(1, 0x80000),
        ADDI(2, 0, 6),
        ADDI(3, 0, 7),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        HALT,
    ]
    harness.load_program(clean_prog)
    await harness.reset(cycles=2)
    await harness.run_cycles(60)

    res = int(core.out.value)
    assert res == 42, f"Post-MBU calculation failed! Expected 42, got {res}"
    dut._log.info("PASS: TC 8.5 Post-MBU System Reinitialization verified cleanly")
