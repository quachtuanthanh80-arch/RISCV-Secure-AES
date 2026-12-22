"""
Adversarial Empirical Stress Harness for RISC-V ACT, Branch Equalizer, and Profiling.
Agent: challenger_m4_act_stress
Roles: critic, specialist
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles, Timer


def R_TYPE(funct7, rs2, rs1, funct3, rd, opcode=0x33):
    return ((funct7 & 0x7F) << 25) | ((rs2 & 0x1F) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

def I_TYPE(imm, rs1, funct3, rd, opcode=0x13):
    return ((imm & 0xFFF) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

def B_TYPE(offset, rs2, rs1, funct3, opcode=0x63):
    imm12 = (offset >> 12) & 0x1
    imm10_5 = (offset >> 5) & 0x3F
    imm4_1 = (offset >> 1) & 0xF
    imm11 = (offset >> 11) & 0x1
    return (imm12 << 31) | (imm10_5 << 25) | ((rs2 & 0x1F) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | (imm4_1 << 8) | (imm11 << 7) | (opcode & 0x7F)

def U_TYPE(imm, rd, opcode=0x37):
    return ((imm & 0xFFFFF) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

def J_TYPE(offset, rd, opcode=0x6F):
    imm20 = (offset >> 20) & 0x1
    imm10_1 = (offset >> 1) & 0x3FF
    imm11 = (offset >> 11) & 0x1
    imm19_12 = (offset >> 12) & 0xFF
    return (imm20 << 31) | (imm10_1 << 21) | (imm11 << 20) | (imm19_12 << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

def S_TYPE(imm, rs2, rs1, funct3=0x2, opcode=0x23):
    imm11_5 = (imm >> 5) & 0x7F
    imm4_0 = imm & 0x1F
    return (imm11_5 << 25) | ((rs2 & 0x1F) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | (imm4_0 << 7) | (opcode & 0x7F)

def LOAD_TYPE(imm, rs1, funct3=0x2, rd=1, opcode=0x03):
    return ((imm & 0xFFF) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

NOP = 0x00000013
HALT = 0x0000006F


async def run_prog(dut, program, cycles=40):
    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP
    for i, instr in enumerate(program):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, cycles)


def read_reg(dut, reg_idx):
    return int(dut.u_cpu.u_regfile.registers[reg_idx].value)


# ==============================================================================
# CHALLENGE 1: Exhaustive x0 Hardwiring and RAW Hazard Invariance
# ==============================================================================
@cocotb.test()
async def test_adversarial_x0_exhaustive_invariance(dut):
    """Stress-test that x0 remains strictly 0 across all operations and forwardings."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # PC 0x00: Attempt writing to x0 via ADDI
        I_TYPE(0x7FF, 0, 0, 0),             # addi x0, x0, 0x7FF
        # PC 0x04: Attempt writing to x0 via LUI
        U_TYPE(0x12345, 0),                 # lui x0, 0x12345
        # PC 0x08: Setup non-zero registers
        I_TYPE(10, 0, 0, 1),                # addi x1, x0, 10
        # PC 0x0C: Setup x2
        I_TYPE(20, 0, 0, 2),                # addi x2, x0, 20
        # PC 0x10: Attempt writing to x0 via R-type ADD
        R_TYPE(0x00, 2, 1, 0, 0),           # add x0, x1, x2 (30)
        # PC 0x14: Attempt writing to x0 via R-type SUB
        R_TYPE(0x20, 2, 1, 0, 0),           # sub x0, x1, x2 (-10)
        # PC 0x18: Attempt writing to x0 via JAL (target = PC + 8 = 0x20)
        J_TYPE(8, 0),                       # jal x0, +8
        # PC 0x1C: (skipped)
        NOP,
        # PC 0x20: Setup jump target for JALR in x5 (PC 0x28)
        I_TYPE(0x28, 0, 0, 5),              # addi x5, x0, 0x28
        # PC 0x24: Attempt writing to x0 via JALR
        I_TYPE(0, 5, 0, 0, opcode=0x67),    # jalr x0, 0(x5) -> jumps to PC 0x28
        # PC 0x28: Write to DMEM and attempt loading into x0
        S_TYPE(0, 1, 0, funct3=0x2),        # sw x1, 0(x0) -> store 10 at DMEM[0]
        # PC 0x2C: Load from DMEM[0] into x0
        LOAD_TYPE(0, 0, funct3=0x2, rd=0),  # lw x0, 0(x0) -> load into x0
        # PC 0x30: Crucial RAW Forwarding Test:
        # Write 999 to x0, then immediately read x0 into x3
        I_TYPE(999, 0, 0, 0),               # addi x0, x0, 999
        # PC 0x34: Read x0 immediately
        I_TYPE(50, 0, 0, 3),                # addi x3, x0, 50 (must be 50, NOT 1049!)
        # PC 0x38: R-type using x0
        R_TYPE(0x00, 0, 3, 0, 4),           # add x4, x3, x0  (must be 50, NOT 1049!)
        # PC 0x3C: HALT
        HALT,
    ]

    await run_prog(dut, program, cycles=45)

    assert read_reg(dut, 0) == 0, f"VIOLATION: x0 is non-zero: 0x{read_reg(dut, 0):08x}!"
    assert read_reg(dut, 3) == 50, f"VIOLATION: RAW hazard leaked write to x0! Expected 50, got {read_reg(dut, 3)}"
    assert read_reg(dut, 4) == 50, f"VIOLATION: Forwarding leaked write to x0! Expected 50, got {read_reg(dut, 4)}"

    # Check that x0 parity error was never triggered
    parity_err_rs1 = int(dut.u_cpu.u_regfile.rs1_parity_err.value)
    parity_err_rs2 = int(dut.u_cpu.u_regfile.rs2_parity_err.value)
    assert parity_err_rs1 == 0 and parity_err_rs2 == 0, "x0 raised false parity error!"
    dut._log.info("CHALLENGE 1 PASSED: x0 is mathematically immutable (0x00000000) under all operations and forwarding.")


# ==============================================================================
# CHALLENGE 2: Extreme Signed vs Unsigned Comparisons (INT_MIN, INT_MAX, -1, 1)
# ==============================================================================
@cocotb.test()
async def test_adversarial_signed_unsigned_extreme_boundaries(dut):
    """Stress-test comparisons at boundary limits: INT_MIN (0x80000000) vs INT_MAX (0x7FFFFFFF)."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # x1 = INT_MIN (0x80000000) = -2,147,483,648
        U_TYPE(0x80000, 1),
        # x2 = INT_MAX (0x7FFFFFFF) = +2,147,483,647
        U_TYPE(0x80000, 2),
        I_TYPE(-1, 2, 0, 2),

        # 1. SLT: INT_MIN < INT_MAX (signed: -2.14B < +2.14B -> 1)
        R_TYPE(0x00, 2, 1, 0x2, 3),

        # 2. SLTU: INT_MIN < INT_MAX (unsigned: 0x80000000 < 0x7FFFFFFF -> 0)
        R_TYPE(0x00, 2, 1, 0x3, 4),

        # 3. SLT: INT_MAX < INT_MIN (signed: +2.14B < -2.14B -> 0)
        R_TYPE(0x00, 1, 2, 0x2, 5),

        # 4. SLTU: INT_MAX < INT_MIN (unsigned: 0x7FFFFFFF < 0x80000000 -> 1)
        R_TYPE(0x00, 1, 2, 0x3, 6),

        # 5. SLT: -1 vs 1 (signed: -1 < 1 -> 1)
        I_TYPE(-1, 0, 0, 7),
        I_TYPE(1, 0, 0, 8),
        R_TYPE(0x00, 8, 7, 0x2, 9),

        # 6. SLTU: -1 vs 1 (unsigned: 0xFFFFFFFF < 1 -> 0)
        R_TYPE(0x00, 8, 7, 0x3, 10),

        # 7. Branch condition tests with INT_MIN and INT_MAX:
        # x11 accumulator for branch test flags
        I_TYPE(0, 0, 0, 11),

        # BLT INT_MIN, INT_MAX (taken -> should add 1)
        B_TYPE(8, 2, 1, 0x4),
        I_TYPE(100, 11, 0, 11),             # skipped
        I_TYPE(1, 11, 0, 11),               # x11 += 1 (x11 = 1)

        # BLTU INT_MIN, INT_MAX (not taken -> should execute next)
        B_TYPE(8, 2, 1, 0x6),
        I_TYPE(2, 11, 0, 11),               # x11 += 2 (x11 = 3)

        # BGEU INT_MIN, INT_MAX (taken -> should add 4)
        B_TYPE(8, 2, 1, 0x7),
        I_TYPE(100, 11, 0, 11),             # skipped
        I_TYPE(4, 11, 0, 11),               # x11 += 4 (x11 = 7)

        HALT,
    ]

    await run_prog(dut, program, cycles=40)

    assert read_reg(dut, 3) == 1, f"SLT (INT_MIN < INT_MAX) expected 1, got {read_reg(dut, 3)}"
    assert read_reg(dut, 4) == 0, f"SLTU (INT_MIN < INT_MAX) expected 0, got {read_reg(dut, 4)}"
    assert read_reg(dut, 5) == 0, f"SLT (INT_MAX < INT_MIN) expected 0, got {read_reg(dut, 5)}"
    assert read_reg(dut, 6) == 1, f"SLTU (INT_MAX < INT_MIN) expected 1, got {read_reg(dut, 6)}"
    assert read_reg(dut, 9) == 1, f"SLT (-1 < 1) expected 1, got {read_reg(dut, 9)}"
    assert read_reg(dut, 10) == 0, f"SLTU (-1 < 1) expected 0, got {read_reg(dut, 10)}"
    assert read_reg(dut, 11) == 7, f"Branch boundary conditions failed! Expected 7, got {read_reg(dut, 11)}"

    dut._log.info("CHALLENGE 2 PASSED: Signed vs Unsigned extreme boundaries (INT_MIN/INT_MAX) verified 100% compliant.")


# ==============================================================================
# CHALLENGE 3: Shift Amount Masking (Only Low 5 Bits of rs2)
# ==============================================================================
@cocotb.test()
async def test_adversarial_shift_amount_masking(dut):
    """Verify that SLL, SRL, and SRA strictly mask rs2 to the lower 5 bits (rs2[4:0])."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # x1 = 0x00000001
        I_TYPE(1, 0, 0, 1),
        # x2 = 0x00000024 (36: low 5 bits = 4, bit 5 = 1)
        I_TYPE(0x24, 0, 0, 2),
        # x3 = 0xFFFFFFE4 (-28: low 5 bits = 4, upper 27 bits = all 1s)
        I_TYPE(-28, 0, 0, 3),

        # 1. SLL with rs2=0x24: 1 << 4 = 16 (0x10)
        R_TYPE(0x00, 2, 1, 0x1, 4),

        # 2. SLL with rs2=0xFFFFFFE4: 1 << 4 = 16 (0x10)
        R_TYPE(0x00, 3, 1, 0x1, 5),

        # 3. SRL with rs2=0x24: 0x80000000 >> 4 = 0x08000000
        U_TYPE(0x80000, 6),                 # x6 = 0x80000000
        R_TYPE(0x00, 2, 6, 0x5, 7),

        # 4. SRA with rs2=0xFFFFFFE4: 0x80000000 >>> 4 = 0xF8000000
        R_TYPE(0x20, 3, 6, 0x5, 8),

        # 5. SLL with rs2=0x20 (32: low 5 bits = 0 -> shift by 0 = no change)
        I_TYPE(0x20, 0, 0, 9),
        R_TYPE(0x00, 9, 6, 0x1, 10),

        # 6. SLL with rs2=0x3F (63: low 5 bits = 31 -> 1 << 31 = 0x80000000)
        I_TYPE(0x3F, 0, 0, 11),
        R_TYPE(0x00, 11, 1, 0x1, 12),

        HALT,
    ]

    await run_prog(dut, program, cycles=35)

    assert read_reg(dut, 4) == 0x10, f"SLL with rs2=0x24 expected 0x10, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 5) == 0x10, f"SLL with rs2=0xFFFFFFE4 expected 0x10, got 0x{read_reg(dut, 5):08x}"
    assert read_reg(dut, 7) == 0x08000000, f"SRL with rs2=0x24 expected 0x08000000, got 0x{read_reg(dut, 7):08x}"
    assert read_reg(dut, 8) == 0xF8000000, f"SRA with rs2=0xFFFFFFE4 expected 0xF8000000, got 0x{read_reg(dut, 8):08x}"
    assert read_reg(dut, 10) == 0x80000000, f"SLL with rs2=0x20 expected 0x80000000, got 0x{read_reg(dut, 10):08x}"
    assert read_reg(dut, 12) == 0x80000000, f"SLL with rs2=0x3F expected 0x80000000, got 0x{read_reg(dut, 12):08x}"

    dut._log.info("CHALLENGE 3 PASSED: RV32I shift amount masking (rs2[4:0]) is strictly enforced!")


# ==============================================================================
# CHALLENGE 4: Branch Equalizer Exact Cycle Invariance (Delta T == 0)
# ==============================================================================
@cocotb.test()
async def test_adversarial_branch_equalizer_delta_t_zero(dut):
    """
    Measure cycle latency of BEQ when taken vs not-taken.
    Adversarial verification that Delta T = |T_taken - T_not_taken| == 0 cycles.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Case A: BEQ Taken
    prog_taken = [
        I_TYPE(5, 0, 0, 1),
        I_TYPE(5, 0, 0, 2),
        B_TYPE(8, 2, 1, 0x0),
        I_TYPE(99, 0, 0, 3),
        I_TYPE(42, 0, 0, 3),
        HALT,
    ]

    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP
    for i, instr in enumerate(prog_taken):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1

    cycles_taken = 0
    for _ in range(50):
        await RisingEdge(dut.clk)
        cycles_taken += 1
        if int(dut.u_cpu.u_regfile.registers[3].value) == 42:
            break

    dut._log.info(f"[TIMING PROBE] BEQ Taken Latency to commit x3=42: {cycles_taken} cycles")

    # Case B: BEQ Not Taken
    prog_not_taken = [
        I_TYPE(5, 0, 0, 1),
        I_TYPE(6, 0, 0, 2),
        B_TYPE(8, 2, 1, 0x0),
        I_TYPE(42, 0, 0, 3),
        I_TYPE(99, 0, 0, 3),
        HALT,
    ]

    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP
    for i, instr in enumerate(prog_not_taken):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1

    cycles_not_taken = 0
    for _ in range(50):
        await RisingEdge(dut.clk)
        cycles_not_taken += 1
        if int(dut.u_cpu.u_regfile.registers[3].value) == 42:
            break

    dut._log.info(f"[TIMING PROBE] BEQ Not-Taken Latency to commit x3=42: {cycles_not_taken} cycles")

    delta_t = abs(cycles_taken - cycles_not_taken)
    dut._log.info(f"[EQUALIZER RESULT] Delta T = |{cycles_taken} - {cycles_not_taken}| = {delta_t} cycles")

    assert delta_t == 0, f"VIOLATION: Branch Equalizer timing variance Delta T = {delta_t} != 0 cycles!"
    dut._log.info("CHALLENGE 4 PASSED: Constant-time branch equalizer strictly enforces Delta T = 0 cycles!")


# ==============================================================================
# CHALLENGE 5: Normal ALU Invariance (Zero Bubbles When Branch Not Executed)
# ==============================================================================
@cocotb.test()
async def test_adversarial_alu_zero_bubble_invariance(dut):
    """Verify that pure ALU operations suffer zero bubbles and zero stalls."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        I_TYPE(1, 0, 0, 1),
        I_TYPE(2, 0, 0, 2),
        I_TYPE(3, 0, 0, 3),
        I_TYPE(4, 0, 0, 4),
        I_TYPE(5, 0, 0, 5),
        R_TYPE(0x00, 2, 1, 0, 6),           # add x6, x1, x2
        R_TYPE(0x00, 4, 3, 0, 7),           # add x7, x3, x4
        R_TYPE(0x00, 6, 5, 0, 8),           # add x8, x5, x6
        HALT,
    ]

    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP
    for i, instr in enumerate(program):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1

    bubbles = 0
    stalls = 0
    cycles = 0

    for _ in range(25):
        await RisingEdge(dut.clk)
        cycles += 1
        if int(dut.u_cpu.Instr_ID.value) == HALT:
            break  # the HALT jump itself flushes IF/ID
        if int(dut.u_cpu.u_hazard.flush_ID.value) == 1:
            bubbles += 1
        if int(dut.u_cpu.u_hazard.stall_ID.value) == 1:
            stalls += 1

    dut._log.info(f"ALU Stream Cycles: {cycles}, Equalizer Bubbles: {bubbles}, ID Stalls: {stalls}")
    assert bubbles == 0, f"VIOLATION: Branch equalizer inserted {bubbles} bubbles on non-branch stream!"
    assert stalls == 0, f"VIOLATION: Hazard unit stalled {stalls} times on pure ALU stream!"

    dut._log.info("CHALLENGE 5 PASSED: Normal ALU stream has 0 branch equalizer bubbles and 0 pipeline stalls.")
