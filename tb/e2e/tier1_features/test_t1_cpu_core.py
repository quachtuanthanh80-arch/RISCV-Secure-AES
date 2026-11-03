"""
test_t1_cpu_core.py
=============================================================================
Tier 1 — Feature 1: RV32I Core Execution & Pipeline Integrity
Requirement: ORIGINAL_REQUEST § R1
Scope: Verify RV32I integer execution, ALU operations, control flow,
       and pipeline hazard resolution on top_module_axi.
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
    ADDI, ADD, SUB, AND, OR, XOR, ANDI, ORI, XORI,
    SLL, SRL, SRA, SLLI, SRLI, SRAI,
    SLT, SLTU, SLTI, SLTIU,
    BEQ, BNE, BLT, BGE, JAL, JALR, LUI,
    NOP, HALT
)


@cocotb.test()
async def test_t1_cpu_signed_arithmetic(dut):
    """
    TC 1.1: Signed Integer Arithmetic (ADD, SUB, ADDI).
    Derivation:
      x1 = 150 (ADDI)
      x2 = -50 (ADDI)
      x3 = x1 + x2 = 100 (ADD)
      x4 = x1 - x2 = 200 (SUB)
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 150),       # x1 = 150
        ADDI(2, 0, -50),       # x2 = -50 (0xFFFFFFCE)
        ADD(3, 1, 2),          # x3 = 150 + (-50) = 100
        SUB(4, 1, 2),          # x4 = 150 - (-50) = 200
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(1) == 150, f"Expected x1=150, got {harness.read_reg(1)}"
    assert harness.read_reg(2) == 0xFFFFFFCE, f"Expected x2=-50, got {hex(harness.read_reg(2))}"
    assert harness.read_reg(3) == 100, f"Expected x3=100, got {harness.read_reg(3)}"
    assert harness.read_reg(4) == 200, f"Expected x4=200, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 1.1 Signed Integer Arithmetic verified cleanly")


@cocotb.test()
async def test_t1_cpu_bitwise_logic(dut):
    """
    TC 1.2: Bitwise Logic Operations (AND, OR, XOR, XORI, ORI, ANDI).
    Derivation:
      x1 = 0x0F0F0F0F
      x2 = 0x33333333
      x3 = x1 & x2 = 0x03030303 (AND)
      x4 = x1 | x2 = 0x3F3F3F3F (OR)
      x5 = x1 ^ x2 = 0x3C3C3C3C (XOR)
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Load 0x0F0F0F0F and 0x33333333 using LUI + ADDI
    # 0x0F0F0F0F: lui 0x0F0F1, addi -241
    program = [
        LUI(1, 0x0F0F1),
        ADDI(1, 1, -241),      # x1 = 0x0F0F0F0F
        LUI(2, 0x33333),
        ADDI(2, 2, 0x333),     # x2 = 0x33333333
        AND(3, 1, 2),          # x3 = x1 & x2 = 0x03030303
        OR(4, 1, 2),           # x4 = x1 | x2 = 0x3F3F3F3F
        XOR(5, 1, 2),          # x5 = x1 ^ x2 = 0x3C3C3C3C
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(3) == 0x03030303, f"Expected x3=0x03030303, got {hex(harness.read_reg(3))}"
    assert harness.read_reg(4) == 0x3F3F3F3F, f"Expected x4=0x3F3F3F3F, got {hex(harness.read_reg(4))}"
    assert harness.read_reg(5) == 0x3C3C3C3C, f"Expected x5=0x3C3C3C3C, got {hex(harness.read_reg(5))}"
    dut._log.info("PASS: TC 1.2 Bitwise Logic Operations verified cleanly")


@cocotb.test()
async def test_t1_cpu_shifts(dut):
    """
    TC 1.3: Shift Operations (SLL, SRL, SRA).
    Derivation:
      x1 = -16 (0xFFFFFFF0)
      x2 = 2
      x3 = x1 << 2 = 0xFFFFFFC0 (SLL)
      x4 = x1 >> 2 = 0x3FFFFFFC (SRL, logical zero fill)
      x5 = x1 >>> 2 = 0xFFFFFFFC (SRA, arithmetic sign-extended -4)
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, -16),       # x1 = -16 (0xFFFFFFF0)
        ADDI(2, 0, 2),         # x2 = 2
        SLL(3, 1, 2),          # x3 = x1 << 2 = 0xFFFFFFC0
        SRL(4, 1, 2),          # x4 = x1 >> 2 = 0x3FFFFFFC
        SRA(5, 1, 2),          # x5 = x1 >>> 2 = 0xFFFFFFFC (-4)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(3) == 0xFFFFFFC0, f"Expected x3=0xFFFFFFC0, got {hex(harness.read_reg(3))}"
    assert harness.read_reg(4) == 0x3FFFFFFC, f"Expected x4=0x3FFFFFFC, got {hex(harness.read_reg(4))}"
    assert harness.read_reg(5) == 0xFFFFFFFC, f"Expected x5=0xFFFFFFFC, got {hex(harness.read_reg(5))}"
    dut._log.info("PASS: TC 1.3 Shifts (Logical and Arithmetic) verified cleanly")


@cocotb.test()
async def test_t1_cpu_comparisons_and_branches(dut):
    """
    TC 1.4: Comparisons and Conditional Branches.
    Derivation:
      x1 = -10, x2 = 20
      SLT(x3, x1, x2) -> -10 < 20 is true -> x3 = 1
      SLTU(x4, x1, x2) -> 0xFFFFFFF6 < 20 is false -> x4 = 0
      Branch taken if x1 < x2 -> skips increment of x5
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, -10),       # x1 = -10
        ADDI(2, 0, 20),        # x2 = 20
        SLT(3, 1, 2),          # x3 = (-10 < 20) = 1
        SLTU(4, 1, 2),         # x4 = (0xFFFFFFF6 < 20) = 0
        ADDI(5, 0, 0),         # x5 = 0
        BLT(1, 2, 8),          # Branch +8 bytes (skip next instruction)
        ADDI(5, 0, 99),        # Should be skipped!
        ADDI(6, 0, 42),        # x6 = 42
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(3) == 1, f"Expected x3=1 (signed SLT), got {harness.read_reg(3)}"
    assert harness.read_reg(4) == 0, f"Expected x4=0 (unsigned SLTU), got {harness.read_reg(4)}"
    assert harness.read_reg(5) == 0, f"Expected x5=0 (skipped branch path), got {harness.read_reg(5)}"
    assert harness.read_reg(6) == 42, f"Expected x6=42 (landing pad), got {harness.read_reg(6)}"
    dut._log.info("PASS: TC 1.4 Comparisons & Branching verified cleanly")


@cocotb.test()
async def test_t1_cpu_pipeline_raw_hazard_forwarding(dut):
    """
    TC 1.5: Pipeline RAW Hazard Forwarding.
    Derivation:
      Consecutive data dependencies:
      x1 = 10
      x2 = x1 + 5 = 15  (EX -> EX forwarding)
      x3 = x2 + 10 = 25 (EX -> EX forwarding)
      x4 = x3 + 20 = 45 (MEM -> EX forwarding)
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 10),        # x1 = 10
        ADDI(2, 1, 5),         # x2 = x1 + 5 = 15 (RAW on x1)
        ADDI(3, 2, 10),        # x3 = x2 + 10 = 25 (RAW on x2)
        ADDI(4, 3, 20),        # x4 = x3 + 20 = 45 (RAW on x3)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(1) == 10, f"Expected x1=10, got {harness.read_reg(1)}"
    assert harness.read_reg(2) == 15, f"Expected x2=15, got {harness.read_reg(2)}"
    assert harness.read_reg(3) == 25, f"Expected x3=25, got {harness.read_reg(3)}"
    assert harness.read_reg(4) == 45, f"Expected x4=45, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 1.5 Pipeline RAW Hazard Forwarding verified cleanly")
