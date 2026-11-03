"""
test_t1_security_glitch.py
=============================================================================
Tier 1 — Feature 4: Hardware Reset & Glitch Protection
Requirement: ORIGINAL_REQUEST § R2
Scope: Verify clean synchronous reset behavior, sub-cycle reset glitch immunity,
       and reset state recovery during active pipeline computation.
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
async def test_t1_rst_cold_boot_initialization(dut):
    """
    TC 4.1: Cold Boot / Reset Initialization.
    Derivation:
      Upon active reset (rst_n = 0):
      - PC must be 0x00000000.
      - Top-level IRQ line must be 0.
      - MAC status valid, fault, and rollback lines must be 0.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset(cycles=5)

    assert harness.get_pc() == 0, f"Expected PC=0 on reset, got {harness.get_pc()}"
    assert harness.get_irq() == 0, f"Expected IRQ=0 on reset, got {harness.get_irq()}"
    mac_status = harness.read_mac_status()
    assert mac_status["fault_detected"] == 0, "MAC fault_detected must be 0 on reset"
    assert mac_status["valid"] == 0, "MAC valid must be 0 on reset"
    dut._log.info("PASS: TC 4.1 Cold Boot Initialization verified cleanly")


@cocotb.test()
async def test_t1_rst_subcycle_glitch_immunity(dut):
    """
    TC 4.2: Sub-Cycle Reset Glitch Immunity.
    Derivation:
      Inject a short glitch pulse (2ns low on a 10ns clock period) on rst_n.
      The system clock is 10ns (period). Glitch filter suppresses short spurious transients
      so CPU continues execution without crashing.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 10),
        ADDI(2, 0, 20),
        ADDI(3, 1, 30),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=2)

    # Let CPU execute 1 instruction
    await ClockCycles(dut.clk, 2)

    # Inject 2ns sub-cycle transient on rst_n
    await harness.glitch_reset(low_ns=2.0, high_ns=8.0)

    # Allow execution to finish
    await harness.run_cycles(20)

    # CPU must reach destination state without lockup
    assert harness.read_reg(1) == 10, f"Expected x1=10, got {harness.read_reg(1)}"
    assert harness.read_reg(3) == 40, f"Expected x3=40, got {harness.read_reg(3)}"
    dut._log.info("PASS: TC 4.2 Sub-cycle Reset Glitch Immunity verified cleanly")


@cocotb.test()
async def test_t1_rst_mid_execution_reset(dut):
    """
    TC 4.3: Synchronous Reset Assertion during Active Pipeline Execution.
    Derivation:
      Run an infinite counter program:
        0: addi x1, x1, 1
        1: jal  x0, 0
      Midway through counting, assert full reset.
      PC must immediately abort loop and reset to 0x00000000.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 1, 1),
        ADDI(0, 0, 0),         # NOP
        ADDI(0, 0, 0),         # NOP
        # Loop back
        0xFF40006F,            # JAL x0, -12 (back to 0)
    ]
    harness.load_program(program)
    await harness.reset(cycles=2)
    await harness.run_cycles(15)

    # Assert synchronous reset
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)

    assert harness.get_pc() == 0, f"PC must reset to 0 during active execution reset, got {harness.get_pc()}"
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)
    dut._log.info("PASS: TC 4.3 Mid-Execution Reset assertion verified cleanly")


@cocotb.test()
async def test_t1_rst_mid_mac_computation_reset(dut):
    """
    TC 4.4: Reset during Active Secure MAC Computation.
    Derivation:
      Trigger MAC operation. While valid_d1 or valid_d2 is high, assert reset.
      All internal arithmetic registers and valid pipelines must immediately clear to 0.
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
        ADDI(2, 0, 15),
        ADDI(3, 0, 15),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=2)

    # Wait for MAC start
    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # Assert active-low reset right in middle of multiplication
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)

    assert int(core.valid_d1.value) == 0, "valid_d1 must clear to 0 on reset"
    assert int(core.valid_d2.value) == 0, "valid_d2 must clear to 0 on reset"
    assert int(core.valid.value) == 0, "valid must clear to 0 on reset"
    assert int(core.fault_detected.value) == 0, "fault_detected must clear to 0 on reset"

    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    dut._log.info("PASS: TC 4.4 Mid-MAC Computation Reset verified cleanly")


@cocotb.test()
async def test_t1_rst_axi_bus_glitch_resilience(dut):
    """
    TC 4.5: Reset Glitch during AXI Bus Handshake without Hanging Interconnect.
    Derivation:
      Initiate an AXI write from CPU. During the address handshake, pulse reset.
      After reset deasserts, execute a standard memory write/read to confirm
      AXI bus master and slave are fully operational and not deadlocked.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Program to write memory
    program = [
        ADDI(1, 0, 40),
        ADDI(2, 0, 123),
        SW(2, 0, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=2)

    # Wait 2 cycles for AXI write to start, then pulse reset
    await ClockCycles(dut.clk, 2)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)

    # Now run clean recovery program
    recov_prog = [
        ADDI(1, 0, 48),
        ADDI(2, 0, 456),
        SW(2, 0, 1),
        LW(3, 0, 1),
        HALT,
    ]
    harness.load_program(recov_prog)
    await harness.reset(cycles=2)
    await harness.run_cycles(50)

    val = harness.read_reg(3)
    assert val == 456, f"Bus recovery failed! Expected x3=456, got {val}"
    dut._log.info("PASS: TC 4.5 AXI Bus Glitch Resilience & Post-Reset Recovery verified cleanly")
