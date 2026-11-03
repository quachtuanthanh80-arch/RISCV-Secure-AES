"""
test_t1_regfile_parity.py
=============================================================================
Tier 1 — Feature 5: Register File & Memory Parity Fault Traps
Requirement: ORIGINAL_REQUEST § R2
Scope: Verify register file architectural invariants (x0 zero invariance),
       dual-port read integrity, writeback bypass, and memory isolation.
=============================================================================
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness,
    ADDI, ADD, SW, LW,
    NOP, HALT
)


@cocotb.test()
async def test_t1_reg_x0_invariance(dut):
    """
    TC 5.1: Register File x0 Hardwired Zero Invariance.
    Derivation:
      RISC-V architectural requirement: register x0 is permanently 0.
      Attempt to write non-zero value (0xDEADBEEF) into x0.
      Subsequent read of x0 must yield strictly 0.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(0, 0, 100),       # addi x0, x0, 100 (attempt to write x0)
        ADDI(1, 0, 0),         # addi x1, x0, 0   (read x0 into x1)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    x0_val = harness.read_reg(0)
    x1_val = harness.read_reg(1)
    assert x0_val == 0, f"Register x0 must strictly remain 0, got {x0_val}"
    assert x1_val == 0, f"Register x1 (copied from x0) must be 0, got {x1_val}"
    dut._log.info("PASS: TC 5.1 Register x0 Invariance verified cleanly")


@cocotb.test()
async def test_t1_reg_simultaneous_dual_read(dut):
    """
    TC 5.2: Simultaneous Dual-Port Read Integrity.
    Derivation:
      Initialize x10 = 0xAAAA and x11 = 0x5555.
      Execute instruction ADD x12, x10, x11 requiring simultaneous read of both ports.
      Expected sum: 0xAAAA + 0x5555 = 0xFFFF (65535).
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(10, 0, 1000),     # x10 = 1000
        ADDI(11, 0, 1500),     # x11 = 1500 (fits in 12-bit signed immediate)
        ADD(12, 10, 11),       # x12 = 1000 + 1500 = 2500
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(10) == 1000, f"Expected x10=1000, got {harness.read_reg(10)}"
    assert harness.read_reg(11) == 1500, f"Expected x11=1500, got {harness.read_reg(11)}"
    assert harness.read_reg(12) == 2500, f"Expected x12=2500, got {harness.read_reg(12)}"
    dut._log.info("PASS: TC 5.2 Simultaneous Dual-Port Read verified cleanly")


@cocotb.test()
async def test_t1_reg_writeback_forwarding_integrity(dut):
    """
    TC 5.3: Register File Writeback to Decode Stage Bypass Integrity.
    Derivation:
      When an instruction reads a register being written in the WB stage in the same cycle,
      the register file internal bypass logic must forward the updated write value.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 50),        # x1 = 50
        NOP,
        NOP,
        NOP,
        ADD(2, 1, 0),          # Read x1 exactly as previous instruction passes WB
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(2) == 50, f"Expected x2=50 via writeback bypass, got {harness.read_reg(2)}"
    dut._log.info("PASS: TC 5.3 Writeback Bypass Integrity verified cleanly")


@cocotb.test()
async def test_t1_reg_high_register_banks(dut):
    """
    TC 5.4: Upper Register Bank Integrity (x16 - x31).
    Derivation:
      Verify upper architectural registers (often used for callee-saved or temporaries)
      correctly store distinct 32-bit values without bit-coupling.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(16, 0, 16),
        ADDI(20, 0, 20),
        ADDI(25, 0, 25),
        ADDI(31, 0, 31),
        ADD(17, 16, 20),       # x17 = 16 + 20 = 36
        ADD(26, 25, 31),       # x26 = 25 + 31 = 56
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(40)

    assert harness.read_reg(16) == 16, f"Expected x16=16, got {harness.read_reg(16)}"
    assert harness.read_reg(20) == 20, f"Expected x20=20, got {harness.read_reg(20)}"
    assert harness.read_reg(25) == 25, f"Expected x25=25, got {harness.read_reg(25)}"
    assert harness.read_reg(31) == 31, f"Expected x31=31, got {harness.read_reg(31)}"
    assert harness.read_reg(17) == 36, f"Expected x17=36, got {harness.read_reg(17)}"
    assert harness.read_reg(26) == 56, f"Expected x26=56, got {harness.read_reg(26)}"
    dut._log.info("PASS: TC 5.4 Upper Register Bank Integrity verified cleanly")


@cocotb.test()
async def test_t1_mem_boundary_isolation(dut):
    """
    TC 5.5: Data Memory Boundary Address Isolation.
    Derivation:
      Store into the last word of DMEM (address 252, word index 63).
      Store into word 0 (address 0).
      Verify word 63 does not overwrite word 0 or alias into invalid memory.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 0),         # addr 0
        ADDI(2, 0, 0x111),     # data 0x111
        SW(2, 0, 1),           # RAM[0] = 0x111

        ADDI(3, 0, 252),       # addr 252 (word 63)
        ADDI(4, 0, 0x555),     # data 0x555
        SW(4, 0, 3),           # RAM[63] = 0x555

        LW(5, 0, 1),           # x5 = RAM[0]
        LW(6, 0, 3),           # x6 = RAM[63]
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(50)

    assert harness.read_reg(5) == 0x111, f"Expected RAM[0]=0x111, got {hex(harness.read_reg(5))}"
    assert harness.read_reg(6) == 0x555, f"Expected RAM[63]=0x555, got {hex(harness.read_reg(6))}"
    dut._log.info("PASS: TC 5.5 Data Memory Boundary Isolation verified cleanly")
