# test_t2_isa_hazard_corners.py
# Equal-operand compares, shift amounts 0/1/31, load-use and branch/JALR RAW distances, and a corrupted x0 on top_module_axi.

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[3]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness, ADDI, ADD, LW, LUI, BEQ, BNE, JALR, SLT, SLTU, SLTI, SLTIU, SLL, SRL, SRA, SLLI, SRLI, SRAI, NOP, HALT)


async def run(dut, program, cycles, dmem=None):
    harness = SoCE2EHarness(dut)
    for word, value in (dmem or {}).items():
        harness.write_dmem_word(word, value)
    harness.load_program(program)
    await harness.reset(cycles=4)
    await harness.run_cycles(cycles)
    return harness


@cocotb.test()
async def test_t2_compare_equal_operands(dut):
    """SLT/SLTU/SLTI/SLTIU return 0 when both operands are equal, including INT_MIN, -1 and 0."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    for setup in (LUI(1, 0x80000), ADDI(1, 0, -1), ADDI(1, 0, 0), ADDI(1, 0, 7)):
        h = await run(dut, [setup, ADDI(2, 1, 0), *[ADDI(r, 0, 5) for r in (3, 4)], SLT(3, 1, 2), SLTU(4, 1, 2), HALT], 40)
        assert (h.read_reg(3), h.read_reg(4)) == (0, 0), f"equal operands {h.read_reg(1):#x} compared as less-than"
    h = await run(dut, [ADDI(1, 0, -1), ADDI(3, 0, 5), ADDI(4, 0, 5), SLTI(3, 1, -1), SLTIU(4, 1, -1), HALT], 40)
    assert (h.read_reg(3), h.read_reg(4)) == (0, 0)


@cocotb.test()
async def test_t2_shift_amount_boundaries(dut):
    """All six shift instructions with shift amounts 0, 1 and 31 on a negative value."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    value = 0x80000001
    for shamt in (0, 1, 31):
        h = await run(dut, [LUI(1, 0x80000), ADDI(1, 1, 1), ADDI(2, 0, shamt),
                            SLL(3, 1, 2), SRL(4, 1, 2), SRA(5, 1, 2),
                            SLLI(6, 1, shamt), SRLI(7, 1, shamt), SRAI(8, 1, shamt), HALT], 50)
        left = (value << shamt) & 0xFFFFFFFF
        arith = ((value - (1 << 32)) >> shamt) & 0xFFFFFFFF
        got = [h.read_reg(r) for r in range(3, 9)]
        assert got == [left, value >> shamt, arith] * 2, f"shamt={shamt}: {[hex(g) for g in got]}"


@cocotb.test()
async def test_t2_load_use_both_operands_and_back_to_back_loads(dut):
    """A load feeding rs1 and rs2 together, and two consecutive loads whose results are used at once."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    h = await run(dut, [LW(1, 0, 0), ADD(2, 1, 1), LW(3, 0, 0), LW(4, 4, 0), ADD(5, 3, 4), LW(6, 8, 0), LW(7, 0, 6), HALT], 100,
                  dmem={0: 21, 1: 100, 2: 4})
    assert h.read_reg(2) == 42, "load-use on both operands"
    assert h.read_reg(5) == 121, "back-to-back loads"
    assert h.read_reg(7) == 100, "load address taken from the previous load"


@cocotb.test()
async def test_t2_branch_and_jalr_raw_at_every_distance(dut):
    """Branch (rs1 and rs2) and JALR read a register written 1, 2 or 3 instructions earlier."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    for gap in range(3):
        fill = [NOP] * gap
        for branch in (BEQ(1, 2, 8), BEQ(2, 1, 8)):
            h = await run(dut, [ADDI(1, 0, 3), ADDI(2, 0, 9), NOP, NOP, NOP, ADDI(1, 0, 9), *fill, branch, ADDI(10, 0, 1), ADDI(11, 0, 1), HALT], 60)
            assert (h.read_reg(10), h.read_reg(11)) == (0, 1), f"BEQ used a stale operand, distance {gap + 1}"
        h = await run(dut, [ADDI(1, 0, 9), ADDI(2, 0, 9), NOP, NOP, NOP, ADDI(1, 0, 3), *fill, BNE(1, 2, 8), ADDI(10, 0, 1), ADDI(11, 0, 1), HALT], 60)
        assert (h.read_reg(10), h.read_reg(11)) == (0, 1), f"BNE used a stale operand, distance {gap + 1}"
        jalr_pc = 4 * (5 + gap)
        h = await run(dut, [ADDI(1, 0, jalr_pc + 4), NOP, NOP, NOP, ADDI(1, 0, jalr_pc + 8), *fill,
                            JALR(5, 1, 0), ADDI(10, 0, 1), ADDI(11, 0, 1), HALT], 60)
        assert (h.read_reg(10), h.read_reg(11)) == (0, 1), f"JALR used a stale target, distance {gap + 1}"
        assert h.read_reg(5) == jalr_pc + 4


@cocotb.test()
async def test_t2_corrupted_x0_and_unread_register_are_harmless(dut):
    """Upsets in x0 or in a register the instruction does not read never reach data, a fault flag or a trap."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    # LUI immediate 0x00528 puts 5 in the rs1 and rs2 fields although LUI reads neither.
    harness.load_program([NOP] * 6 + [LUI(2, 0x00528), ADD(1, 0, 0), ADDI(3, 0, 7), HALT])
    await harness.reset(cycles=4)
    while int(dut.rst_n_filtered.value) == 0:
        await FallingEdge(dut.clk)
    regfile = dut.u_cpu.u_regfile
    regfile.registers[0].value = 0xDEADBEEF
    regfile.registers[5].value = 0xCAFEBABE
    lui_seen = False
    for _ in range(30):
        await FallingEdge(dut.clk)
        lui_seen |= int(regfile.rs1_addr.value) == 5
        assert int(regfile.regfile_ecc_fault.value) == 0, "false parity fault"
    assert int(regfile.registers[0].value) == 0xDEADBEEF and lui_seen, "the upset was not present while the program ran"
    assert (harness.read_reg(1), harness.read_reg(2), harness.read_reg(3)) == (0, 0x00528000, 7)
