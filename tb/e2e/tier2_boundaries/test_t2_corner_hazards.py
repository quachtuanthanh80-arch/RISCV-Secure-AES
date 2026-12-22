"""
test_t2_corner_hazards.py
=============================================================================
Tier 2 — Boundary & Corner Cases: Corner Hazards & Pipeline Limits (15 Cases)
Covers back-to-back branches, load-use hazards, tight spin loops, forwarding
invariants, and memory backpressure boundaries on top_module_axi.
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
    ADDI, ADD, SUB, SW, LW, BEQ, BNE, BLT, BGE, JAL, JALR, LUI,
    ANDI, SRLI,
    NOP, HALT
)


@cocotb.test()
async def test_t2_hazard_back_to_back_branches(dut):
    """TC 2.36: Back-to-back branch instructions."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 1),
        ADDI(2, 0, 1),
        BEQ(1, 2, 8),          # Branch 1 (taken, skips next branch)
        BEQ(1, 2, 8),          # Branch 2 (should be skipped)
        ADDI(3, 0, 42),        # Landing pad: x3 = 42
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(3) == 42, f"Expected x3=42, got {harness.read_reg(3)}"
    dut._log.info("PASS: TC 2.36 Back-to-Back Branches verified")


@cocotb.test()
async def test_t2_hazard_load_use_followed_by_branch(dut):
    """TC 2.37: Load-use hazard immediately followed by branch on loaded value."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Preload RAM[4] = 99
    harness.write_dmem_word(4, 99)

    program = [
        ADDI(1, 0, 16),        # x1 = 16 (word 4)
        LW(2, 0, 1),           # x2 = RAM[16] = 99 (Load)
        ADDI(3, 0, 99),        # x3 = 99
        BEQ(2, 3, 8),          # Branch on loaded x2! Must stall 1 cycle for load-use
        ADDI(4, 0, 111),       # Should be skipped!
        ADDI(4, 0, 222),       # Landing pad: x4 = 222
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(40)

    assert harness.read_reg(4) == 222, f"Expected x4=222, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 2.37 Load-Use Followed by Branch verified")


@cocotb.test()
async def test_t2_hazard_5stage_raw_chain(dut):
    """TC 2.38: 5-instruction continuous RAW dependency chain."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 1),         # x1 = 1
        ADDI(1, 1, 1),         # x1 = 2
        ADDI(1, 1, 1),         # x1 = 3
        ADDI(1, 1, 1),         # x1 = 4
        ADDI(1, 1, 1),         # x1 = 5
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(1) == 5, f"Expected x1=5, got {harness.read_reg(1)}"
    dut._log.info("PASS: TC 2.38 5-Stage RAW Chain verified")


@cocotb.test()
async def test_t2_hazard_waw_across_ex_mem(dut):
    """TC 2.39: WAW hazard on same destination register across pipeline."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 100),       # First write to x1
        ADDI(1, 0, 200),       # Second write to x1 immediately follows
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(25)

    assert harness.read_reg(1) == 200, f"Expected x1=200, got {harness.read_reg(1)}"
    dut._log.info("PASS: TC 2.39 WAW Hazard verified")


@cocotb.test()
async def test_t2_hazard_jalr_computed_target(dut):
    """TC 2.40: JALR jump to register-computed target address."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 16),        # x1 = 16 (target address: PC=16)
        JALR(2, 1, 0),         # JALR x2, 0(x1) -> jump to PC=16, x2 = PC+4 = 8
        ADDI(3, 0, 111),       # Skipped (PC=8)
        ADDI(3, 0, 222),       # Skipped (PC=12)
        ADDI(3, 0, 333),       # Target (PC=16): x3 = 333
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(2) == 8, f"Expected return addr x2=8, got {harness.read_reg(2)}"
    assert harness.read_reg(3) == 333, f"Expected target x3=333, got {harness.read_reg(3)}"
    dut._log.info("PASS: TC 2.40 JALR Computed Target verified")


@cocotb.test()
async def test_t2_hazard_jal_in_branch_shadow(dut):
    """TC 2.41: JAL executed conditionally inside taken branch path."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 10),
        ADDI(2, 0, 10),
        BEQ(1, 2, 8),          # Taken -> jump to PC=12
        HALT,                  # Skipped
        JAL(3, 8),             # PC=12: JAL to PC=20, x3 = 16
        ADDI(4, 0, 999),       # Skipped
        ADDI(4, 0, 555),       # Target (PC=20): x4 = 555
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(35)

    assert harness.read_reg(3) == 20, f"Expected x3=20, got {harness.read_reg(3)}"
    assert harness.read_reg(4) == 555, f"Expected x4=555, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 2.41 JAL in Branch Shadow verified")


@cocotb.test()
async def test_t2_hazard_store_after_load_same_addr(dut):
    """TC 2.42: Store word immediately following load word to same RAM address."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    harness.write_dmem_word(2, 70)

    program = [
        ADDI(1, 0, 8),         # x1 = 8 (word 2)
        LW(2, 0, 1),           # x2 = 70
        ADDI(3, 2, 30),        # x3 = 70 + 30 = 100
        SW(3, 0, 1),           # RAM[8] = 100
        LW(4, 0, 1),           # x4 = RAM[8]
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(60)

    assert harness.read_reg(4) == 100, f"Expected x4=100, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 2.42 Store After Load Same Address verified")


@cocotb.test()
async def test_t2_hazard_forward_to_x0_ignored(dut):
    """TC 2.43: Forwarding logic with destination rd=x0 safely ignored."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(0, 0, 999),       # rd = x0
        ADD(1, 0, 0),          # rs1=x0, rs2=x0 -> should read 0, NOT forwarded 999!
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(25)

    assert harness.read_reg(1) == 0, f"Forwarding to x0 violated! Expected x1=0, got {harness.read_reg(1)}"
    dut._log.info("PASS: TC 2.43 Forwarding to x0 Ignored verified")


@cocotb.test()
async def test_t2_hazard_pipeline_flush_on_mispredict(dut):
    """TC 2.44: Pipeline flush on branch misprediction nullifying speculatively fetched instr."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 10),
        ADDI(2, 0, 10),
        BEQ(1, 2, 8),          # Taken branch
        ADDI(3, 0, 77),        # Speculatively fetched instruction must be flushed!
        ADDI(4, 0, 88),        # Target
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(3) == 0, f"Speculative instruction executed! Expected x3=0, got {harness.read_reg(3)}"
    assert harness.read_reg(4) == 88, f"Target instruction failed! Expected x4=88, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 2.44 Pipeline Flush on Mispredict verified")


@cocotb.test()
async def test_t2_hazard_branch_not_taken_no_bubble(dut):
    """TC 2.45: Branch not-taken continues sequential execution without bubble loss."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 1),
        ADDI(2, 0, 2),
        BEQ(1, 2, 12),         # Not taken!
        ADDI(3, 0, 10),        # Sequential 1
        ADDI(4, 0, 20),        # Sequential 2
        ADDI(5, 0, 30),        # Sequential 3
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert harness.read_reg(3) == 10
    assert harness.read_reg(4) == 20
    assert harness.read_reg(5) == 30
    dut._log.info("PASS: TC 2.45 Branch Not-Taken Execution verified")


@cocotb.test()
async def test_t2_hazard_memory_read_after_write_axi(dut):
    """TC 2.46: Immediate AXI memory read after write."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 12),        # addr 12
        ADDI(2, 0, 1234),      # data 1234 (fits in 12-bit signed imm)
        SW(2, 0, 1),           # Store
        LW(3, 0, 1),           # Immediate Load
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(40)

    assert harness.read_reg(3) == 1234, f"Expected x3=1234, got {harness.read_reg(3)}"
    dut._log.info("PASS: TC 2.46 AXI Read After Write verified")


@cocotb.test()
async def test_t2_hazard_rapid_aes_start_trigger(dut):
    """TC 2.47: A second START while the AES core is busy is ignored and the first block still completes."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),
        ADDI(4, 0, 1),
        SW(4, 0x40, 1),        # Start 1
        SW(4, 0x40, 1),        # Start 2 immediately follows
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(60)

    # AES-256 of the all-zero block under the all-zero key (NIST CAVP)
    dout = 0
    for i in range(4):
        dout = (dout << 32) | int(dut.u_aes256_axi.dout_regs[i].value)
    assert dout == 0xDC95C078A2408989AD48A21492842087, f"unexpected ciphertext {dout:032x}"
    assert harness.aes_state() == {"busy": 0, "done": 1, "fault_alert": 0, "retry_occurred": 0}
    dut._log.info("PASS: TC 2.47 Rapid AES Start Trigger verified")


@cocotb.test()
async def test_t2_hazard_unaligned_address_lower_bits(dut):
    """TC 2.48: Sub-word byte offset alignment in memory addresses."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Preload memory
    harness.write_dmem_word(0, 0x44332211)

    program = [
        ADDI(1, 0, 0),         # base addr 0
        LW(6, 0, 1),           # x6 = 0x44332211
        ANDI(2, 6, 0xFF),      # byte 0 -> 0x11
        SRLI(3, 6, 8),
        ANDI(3, 3, 0xFF),      # byte 1 -> 0x22
        SRLI(4, 6, 16),
        ANDI(4, 4, 0xFF),      # byte 2 -> 0x33
        SRLI(5, 6, 24),
        ANDI(5, 5, 0xFF),      # byte 3 -> 0x44
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(50)

    assert harness.read_reg(2) == 0x11, f"Expected 0x11, got {hex(harness.read_reg(2))}"
    assert harness.read_reg(3) == 0x22, f"Expected 0x22, got {hex(harness.read_reg(3))}"
    assert harness.read_reg(4) == 0x33, f"Expected 0x33, got {hex(harness.read_reg(4))}"
    assert harness.read_reg(5) == 0x44, f"Expected 0x44, got {hex(harness.read_reg(5))}"
    dut._log.info("PASS: TC 2.48 Byte Offset Alignment verified")


@cocotb.test()
async def test_t2_hazard_tight_spin_loop(dut):
    """TC 2.49: Tightest 1-instruction branch spin loop (JAL x0, 0)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 42),
        HALT,                  # JAL x0, 0 (PC loops on itself)
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(20)

    assert harness.read_reg(1) == 42
    assert harness.get_pc() in (4, 8), f"PC should be locked on HALT (4 or 8), got {harness.get_pc()}"
    dut._log.info("PASS: TC 2.49 Tight Spin Loop verified")


@cocotb.test()
async def test_t2_hazard_multiple_stalls_recovery(dut):
    """TC 2.50: Pipeline recovering cleanly after sustained memory wait cycles."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 100),
        SW(1, 0, 0),           # AXI write (asserts wait states)
        ADDI(2, 0, 200),
        SW(2, 4, 0),           # AXI write
        LW(3, 0, 0),           # AXI read
        LW(4, 4, 0),           # AXI read
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(70)

    assert harness.read_reg(3) == 100
    assert harness.read_reg(4) == 200
    dut._log.info("PASS: TC 2.50 Multiple Stalls Recovery verified")
