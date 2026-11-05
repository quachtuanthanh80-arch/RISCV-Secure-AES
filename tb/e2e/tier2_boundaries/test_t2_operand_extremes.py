"""
test_t2_operand_extremes.py
=============================================================================
Tier 2 — Boundary & Corner Cases: Operand Extremes (20 Test Cases)
Covers maximum/minimum signed INT8/INT16 boundaries, zero operands,
accumulator saturation/overflow limits, residue wrap-around, and ALU limits.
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
    MacGoldenModel,
    ADDI, ADD, SUB, SLL, SRL, SRA, BEQ, BNE, LUI,
    NOP, HALT
)


@cocotb.test()
async def test_t2_op_cpu_alu_max_signed_add(dut):
    """TC 2.14: CPU ALU signed addition overflow edge (0x7FFFFFFF + 1 = 0x80000000)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),
        ADDI(1, 1, -1),        # x1 = 0x80000000 - 1 = 0x7FFFFFFF (max pos 32-bit int)
        ADDI(2, 0, 1),
        ADD(3, 1, 2),          # x3 = 0x80000000 (wraps to negative min)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    val = harness.read_reg(3)
    assert val == 0x80000000, f"Expected 0x80000000, got {hex(val)}"
    dut._log.info("PASS: TC 2.14 CPU ALU Max Signed Add verified")


@cocotb.test()
async def test_t2_op_cpu_alu_max_signed_sub(dut):
    """TC 2.15: CPU ALU signed subtraction underflow edge (0x80000000 - 1 = 0x7FFFFFFF)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),       # x1 = 0x80000000
        ADDI(2, 0, 1),
        SUB(3, 1, 2),          # x3 = 0x7FFFFFFF
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    val = harness.read_reg(3)
    assert val == 0x7FFFFFFF, f"Expected 0x7FFFFFFF, got {hex(val)}"
    dut._log.info("PASS: TC 2.15 CPU ALU Max Signed Sub verified")


@cocotb.test()
async def test_t2_op_cpu_alu_unsigned_overflow(dut):
    """TC 2.16: CPU ALU 32-bit unsigned wrap-around (0xFFFFFFFF + 1 = 0)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, -1),        # x1 = 0xFFFFFFFF
        ADDI(2, 0, 1),         # x2 = 1
        ADD(3, 1, 2),          # x3 = 0
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    val = harness.read_reg(3)
    assert val == 0, f"Expected 0, got {val}"
    dut._log.info("PASS: TC 2.16 CPU ALU Unsigned Overflow verified")


@cocotb.test()
async def test_t2_op_cpu_shift_by_zero(dut):
    """TC 2.17: Shift operations by zero cycles (shamt=0)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 0x123),
        SLL(2, 1, 0),          # x2 = 0x123 << 0
        SRL(3, 1, 0),          # x3 = 0x123 >> 0
        SRA(4, 1, 0),          # x4 = 0x123 >>> 0
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(2) == 0x123, "SLL by 0 failed"
    assert harness.read_reg(3) == 0x123, "SRL by 0 failed"
    assert harness.read_reg(4) == 0x123, "SRA by 0 failed"
    dut._log.info("PASS: TC 2.17 Shift by Zero verified")


@cocotb.test()
async def test_t2_op_cpu_shift_by_31(dut):
    """TC 2.18: Maximum 32-bit shift (shamt=31)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 1),         # x1 = 1
        ADDI(2, 0, 31),        # x2 = 31
        SLL(3, 1, 2),          # x3 = 1 << 31 = 0x80000000
        SRL(4, 3, 2),          # x4 = 0x80000000 >> 31 = 1
        SRA(5, 3, 2),          # x5 = 0x80000000 >>> 31 = 0xFFFFFFFF (-1)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(3) == 0x80000000, f"Expected 0x80000000, got {hex(harness.read_reg(3))}"
    assert harness.read_reg(4) == 1, f"Expected 1, got {harness.read_reg(4)}"
    assert harness.read_reg(5) == 0xFFFFFFFF, f"Expected 0xFFFFFFFF, got {hex(harness.read_reg(5))}"
    dut._log.info("PASS: TC 2.18 Shift by 31 verified")


@cocotb.test()
async def test_t2_op_cpu_branch_max_forward_offset(dut):
    """TC 2.19: Branch forward boundary jumping over intermediate blocks."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 5),
        ADDI(2, 0, 5),
        BEQ(1, 2, 16),         # Branch forward 16 bytes (+4 instructions)
        ADDI(3, 0, 111),       # Skipped
        ADDI(3, 0, 222),       # Skipped
        ADDI(3, 0, 333),       # Skipped
        ADDI(3, 0, 777),       # Landing target: x3 = 777
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(3) == 777, f"Expected x3=777, got {harness.read_reg(3)}"
    dut._log.info("PASS: TC 2.19 Branch Forward Offset verified")


@cocotb.test()
async def test_t2_op_cpu_branch_max_backward_offset(dut):
    """TC 2.20: Branch backward loop counter edge."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 5),         # Loop counter = 5
        ADDI(2, 0, 0),         # Accumulator = 0
        # Loop body (PC=8):
        ADDI(2, 2, 10),        # x2 += 10
        ADDI(1, 1, -1),        # x1 -= 1
        BNE(1, 0, -8),         # Branch backward 8 bytes (PC=16 -> PC=8)
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(60)

    assert harness.read_reg(1) == 0, f"Expected counter x1=0, got {harness.read_reg(1)}"
    assert harness.read_reg(2) == 50, f"Expected accumulator x2=50, got {harness.read_reg(2)}"
    dut._log.info("PASS: TC 2.20 Branch Backward Loop Counter verified")
