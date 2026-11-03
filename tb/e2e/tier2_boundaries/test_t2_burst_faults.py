"""
test_t2_burst_faults.py
=============================================================================
Tier 2 — Boundary & Corner Cases: Burst Faults & Multi-Bit Upsets (15 Cases)
Covers burst fault durations, spatial multi-bit clusters, MSB/LSB boundaries,
pulse trains, and post-burst settling behavior on top_module_axi.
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


async def setup_mac_trigger(harness, dut):
    """Helper to start a MAC operation on the SoC."""
    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 7),
        ADDI(3, 0, 8),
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
    return core


@cocotb.test()
async def test_t2_burst_1cycle_glitch(dut):
    """TC 2.21: Exact 1-cycle transient glitch on product register."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "IRQ must assert for 1-cycle transient glitch"
    dut._log.info("PASS: TC 2.21 1-Cycle Glitch verified")


@cocotb.test()
async def test_t2_burst_2cycle_sustained_glitch(dut):
    """TC 2.22: 2-cycle sustained glitch spanning pipeline stages."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    for _ in range(2):
        await Timer(1, unit="ns")
        harness.inject_product_fault(bit=2)
        await RisingEdge(dut.clk)

    await harness.run_cycles(4)
    assert harness.get_irq() == 1, "IRQ must assert for 2-cycle sustained glitch"
    dut._log.info("PASS: TC 2.22 2-Cycle Sustained Glitch verified")


@cocotb.test()
async def test_t2_burst_3cycle_pipeline_spanning(dut):
    """TC 2.23: 3-cycle glitch spanning pipeline execution."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    for _ in range(3):
        await Timer(1, unit="ns")
        harness.inject_product_fault(bit=1)
        await RisingEdge(dut.clk)

    await harness.run_cycles(4)
    assert harness.get_irq() == 1, "IRQ must assert for 3-cycle pipeline glitch"
    dut._log.info("PASS: TC 2.23 3-Cycle Pipeline Spanning Glitch verified")


@cocotb.test()
async def test_t2_burst_fault_during_reset_release(dut):
    """TC 2.24: Fault injected on first clock cycle following reset deassertion."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset(cycles=3)

    # Immediately inject fault on product register
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=4)
    await harness.run_cycles(5)

    # System must not enter unrecoverable deadlock
    assert harness.get_pc() < 64, "PC out of valid bounds after reset-edge fault"
    dut._log.info("PASS: TC 2.24 Reset Release Edge Fault verified")


@cocotb.test()
async def test_t2_burst_msb_sign_bit_flip(dut):
    """TC 2.25: Bit-flip on MSB (bit 15) of 16-bit product."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=15)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "MSB sign bit-flip must be detected by CED"
    dut._log.info("PASS: TC 2.25 MSB Sign Bit-Flip verified")


@cocotb.test()
async def test_t2_burst_lsb_bit_flip(dut):
    """TC 2.26: Bit-flip on LSB (bit 0) of product."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=0)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "LSB bit-flip must be detected by CED"
    dut._log.info("PASS: TC 2.26 LSB Bit-Flip verified")


@cocotb.test()
async def test_t2_burst_even_bit_flip(dut):
    """TC 2.27: Bit-flip on even bit position (bit 4: +16 = +1 mod 3)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=4)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "Even bit-flip must trigger residue mismatch"
    dut._log.info("PASS: TC 2.27 Even Bit-Flip verified")


@cocotb.test()
async def test_t2_burst_odd_bit_flip(dut):
    """TC 2.28: Bit-flip on odd bit position (bit 5: +32 = +2 mod 3)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=5)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "Odd bit-flip must trigger residue mismatch"
    dut._log.info("PASS: TC 2.28 Odd Bit-Flip verified")


@cocotb.test()
async def test_t2_burst_4bit_quad_upset(dut):
    """TC 2.29: 4-bit simultaneous spatial upset (mask 0x000F)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_mbu_product_fault(mask=0x000F)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "Quad bit upset must trigger IRQ"
    dut._log.info("PASS: TC 2.29 4-Bit Quad Upset verified")


@cocotb.test()
async def test_t2_burst_8bit_byte_upset(dut):
    """TC 2.30: 8-bit entire byte corruption (mask 0x00FF)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_mbu_product_fault(mask=0x00FF)
    await harness.run_cycles(5)

    assert harness.get_irq() == 1, "Full byte corruption must trigger IRQ"
    dut._log.info("PASS: TC 2.30 8-Bit Byte Upset verified")


@cocotb.test()
async def test_t2_burst_high_frequency_pulse_train(dut):
    """TC 2.31: Pulse train fault injection (fault every 2 cycles)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    for _ in range(4):
        await Timer(1, unit="ns")
        harness.inject_product_fault(bit=3)
        await ClockCycles(dut.clk, 2)

    assert harness.get_irq() == 1, "Pulse train must keep IRQ asserted"
    dut._log.info("PASS: TC 2.31 Pulse Train Faults verified")


@cocotb.test()
async def test_t2_burst_fault_on_valid_cycle(dut):
    """TC 2.32: Fault injected on valid output assertion cycle."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    # Wait until valid_d3 (stage immediately preceding valid)
    while int(core.valid_d3.value) == 0:
        await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    # Violate dual-rail invariant on valid cycle
    core.valid_d3_n.value = int(core.valid_d3.value)
    await harness.run_cycles(4)

    assert harness.get_irq() == 1, "Fault on valid output cycle must assert IRQ"
    dut._log.info("PASS: TC 2.32 Fault on Valid Cycle verified")


@cocotb.test()
async def test_t2_burst_fault_on_rollback_cycle(dut):
    """TC 2.33: Fault injection during shadow accumulator rollback copy."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    # First fault triggers rollback
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=1)
    await RisingEdge(dut.clk)

    # Second fault during rollback assertion
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3)
    await harness.run_cycles(4)

    assert harness.get_irq() == 1, "IRQ must remain high through rollback fault"
    dut._log.info("PASS: TC 2.33 Fault on Rollback Cycle verified")


@cocotb.test()
async def test_t2_burst_irq_line_stability(dut):
    """TC 2.34: Verification of glitch-free IRQ output pin stability."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=2)
    await harness.run_cycles(3)

    # Check that IRQ remains 1 without bouncing
    for _ in range(5):
        await RisingEdge(dut.clk)
        assert harness.get_irq() == 1, "IRQ pin experienced illegal glitch/drop!"
    dut._log.info("PASS: TC 2.34 IRQ Pin Stability verified")


@cocotb.test()
async def test_t2_burst_post_burst_settling(dut):
    """TC 2.35: Settling time verification after fault burst stops."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = await setup_mac_trigger(harness, dut)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=2)
    await harness.run_cycles(6)

    # Software clears sticky status
    harness.clear_mac_fault()
    await harness.run_cycles(2)

    assert harness.get_irq() == 0, "IRQ must deassert cleanly within 2 cycles"
    dut._log.info("PASS: TC 2.35 Post-Burst Settling verified")
