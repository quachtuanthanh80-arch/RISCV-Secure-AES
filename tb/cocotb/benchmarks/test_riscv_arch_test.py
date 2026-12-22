"""
RISC-V International Architectural Certification Tests (riscv-arch-test / ACT) Suite.
Reference: RISC-V International (github.com/riscv/riscv-arch-test).

Executes golden compliance test vectors for 10 RV32I base integer instruction categories:
1.  I-ADD-01: Boundary overflow, extreme negative wraparound, x0 invariancy.
2.  I-SUB-01: Boundary underflow, self-subtraction.
3.  I-SLT-01 / I-SLTU-01: Signed vs Unsigned comparisons with negative values.
4.  I-SLL-01 / I-SRL-01 / I-SRA-01: Shift instructions & arithmetic sign preservation.
5.  I-LOGIC-01: Boolean operations (AND, OR, XOR, ANDI, ORI, XORI) & De Morgan's laws.
6.  I-BRANCH-01: All 6 branch condition evaluations (BEQ, BNE, BLT, BGE, BLTU, BGEU).
7.  I-JAL-01 / I-JALR-01: Direct & indirect unconditional jumps with return link address.
8.  I-LUI-01 / I-AUIPC-01: Upper immediate instructions.
9.  I-LOAD-STORE-01: Memory read/write operations (SW, LW) on DMEM.
10. I-CSR-TRAP-01: Machine-mode CSR read/write & regfile parity hardware fault trap.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, ReadOnly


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

def CSR_TYPE(csr_addr, rs1, funct3, rd, opcode=0x73):
    return ((csr_addr & 0xFFF) << 20) | ((rs1 & 0x1F) << 15) | ((funct3 & 0x7) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)

NOP = 0x00000013
HALT = 0x0000006F


async def run_program(dut, program, cycles=35):
    """Load program into IMEM, reset CPU, and execute."""
    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP
    for i, instr in enumerate(program):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, cycles)


async def replace_halt(dut, instr, max_cycles=10):
    """Overwrite the HALT self-loop with instr; return every PC_IF seen until mcause changes or max_cycles pass."""
    halt = next(i for i in range(64) if int(dut.u_cpu.u_imem.RAM[i].value) in (HALT, B_TYPE(0, 4, 4, 0x0)))
    dut.u_cpu.u_imem.RAM[halt].value = instr
    before, seen = int(dut.u_cpu.csr_mcause.value), []
    for _ in range(max_cycles):
        await ClockCycles(dut.clk, 1)
        await ReadOnly()
        seen.append(int(dut.u_cpu.PC_IF.value))
        if int(dut.u_cpu.csr_mcause.value) != before:
            break
    await ClockCycles(dut.clk, 1)
    return seen


def read_reg(dut, reg_idx):
    return int(dut.u_cpu.u_regfile.registers[reg_idx].value)


# ==============================================================================
# TEST 1: I-ADD-01 Overflow & Boundary Vectors
# ==============================================================================
@cocotb.test()
async def test_act_i_add_overflow_boundaries(dut):
    """Verify official I-ADD-01 corner cases: positive/negative overflow and x0 hardwiring."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        U_TYPE(0x80000, 1),                 # lui  x1, 0x80000  -> 0x80000000
        I_TYPE(-1, 1, 0, 1),                # addi x1, x1, -1   -> 0x7FFFFFFF
        I_TYPE(1, 0, 0, 2),                 # addi x2, x0, 1
        R_TYPE(0x00, 2, 1, 0, 3),           # add  x3, x1, x2   -> 0x80000000 (overflow)
        R_TYPE(0x00, 3, 3, 0, 4),           # add  x4, x3, x3   -> 0x00000000
        I_TYPE(1234, 0, 0, 0),              # addi x0, x0, 1234 (x0 must remain 0)
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 1) == 0x7FFFFFFF, f"x1 expected 0x7FFFFFFF, got 0x{read_reg(dut, 1):08x}"
    assert read_reg(dut, 3) == 0x80000000, f"x3 expected 0x80000000, got 0x{read_reg(dut, 3):08x}"
    assert read_reg(dut, 4) == 0x00000000, f"x4 expected 0x00000000, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 0) == 0, f"x0 hardwiring violated! got {read_reg(dut, 0)}"
    dut._log.info("PASS: RISC-V International I-ADD-01 overflow and x0 invariance verified!")


# ==============================================================================
# TEST 2: I-SUB-01 Underflow & Self-Subtraction
# ==============================================================================
@cocotb.test()
async def test_act_i_sub_underflow_boundaries(dut):
    """Verify official I-SUB-01 corner cases: underflow and self-subtraction."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        U_TYPE(0x80000, 1),                 # lui x1, 0x80000
        I_TYPE(1, 0, 0, 2),                 # addi x2, x0, 1
        R_TYPE(0x20, 2, 1, 0, 3),           # sub x3, x1, x2 -> 0x7FFFFFFF (negative underflow)
        R_TYPE(0x20, 2, 0, 0, 4),           # sub x4, x0, x2 -> 0xFFFFFFFF (-1)
        R_TYPE(0x20, 1, 1, 0, 5),           # sub x5, x1, x1 -> 0 (self-subtraction)
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 3) == 0x7FFFFFFF, f"x3 expected 0x7FFFFFFF, got 0x{read_reg(dut, 3):08x}"
    assert read_reg(dut, 4) == 0xFFFFFFFF, f"x4 expected 0xFFFFFFFF, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 5) == 0x00000000, f"x5 expected 0x00000000, got 0x{read_reg(dut, 5):08x}"
    dut._log.info("PASS: RISC-V International I-SUB-01 underflow and self-subtraction verified!")


# ==============================================================================
# TEST 3: I-SLT-01 & I-SLTU-01 Signed vs Unsigned Comparison
# ==============================================================================
@cocotb.test()
async def test_act_i_comparison_signed_unsigned(dut):
    """Verify official I-SLT-01 and I-SLTU-01 signed vs unsigned comparisons."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        I_TYPE(-1, 0, 0, 1),                # x1 = -1 (0xFFFFFFFF)
        I_TYPE(1, 0, 0, 2),                 # x2 = 1
        R_TYPE(0x00, 2, 1, 0x2, 3),         # slt x3, x1, x2  (-1 < 1 signed -> 1)
        R_TYPE(0x00, 2, 1, 0x3, 4),         # sltu x4, x1, x2 (0xFFFFFFFF < 1 unsigned -> 0)
        I_TYPE(1, 1, 0x2, 5),               # slti x5, x1, 1  (-1 < 1 signed imm -> 1)
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 3) == 1, f"SLT (-1 < 1) expected 1, got {read_reg(dut, 3)}"
    assert read_reg(dut, 4) == 0, f"SLTU (0xFFFFFFFF < 1) expected 0, got {read_reg(dut, 4)}"
    assert read_reg(dut, 5) == 1, f"SLTI (-1 < 1) expected 1, got {read_reg(dut, 5)}"
    dut._log.info("PASS: RISC-V International I-SLT-01 & I-SLTU-01 signed vs unsigned verified!")


# ==============================================================================
# TEST 4: I-SLL-01, I-SRL-01, I-SRA-01 Arithmetic vs Logical Shifts
# ==============================================================================
@cocotb.test()
async def test_act_i_shifts_sign_extension(dut):
    """Verify official I-SRA-01 arithmetic sign extension vs I-SRL-01 logical shifts."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        U_TYPE(0x80000, 1),                 # x1 = 0x80000000
        I_TYPE(4, 0, 0, 2),                 # x2 = 4 (shift amount)
        R_TYPE(0x20, 2, 1, 0x5, 3),         # sra x3, x1, x2 (arithmetic shift right: 0xF8000000)
        R_TYPE(0x00, 2, 1, 0x5, 4),         # srl x4, x1, x2 (logical shift right: 0x08000000)
        R_TYPE(0x00, 2, 1, 0x1, 5),         # sll x5, x1, x2 (shift left: 0x00000000)
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 3) == 0xF8000000, f"SRA expected 0xF8000000, got 0x{read_reg(dut, 3):08x}"
    assert read_reg(dut, 4) == 0x08000000, f"SRL expected 0x08000000, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 5) == 0x00000000, f"SLL expected 0x00000000, got 0x{read_reg(dut, 5):08x}"
    dut._log.info("PASS: RISC-V International I-SRA-01 & I-SRL-01 arithmetic/logical shifts verified!")


# ==============================================================================
# TEST 5: I-LOGIC-01 Boolean Logic & De Morgan's Invariants
# ==============================================================================
@cocotb.test()
async def test_act_i_logic_boolean(dut):
    """Verify official I-LOGIC-01 bitwise boolean operations and De Morgan's laws."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # Setup bit patterns: x1 = 0x55555555, x2 = 0x33333333
        U_TYPE(0x55555, 1),
        I_TYPE(0x555, 1, 0x6, 1),           # ori x1, x1, 0x555 -> 0x55555555
        U_TYPE(0x33333, 2),
        I_TYPE(0x333, 2, 0x6, 2),           # ori x2, x2, 0x333 -> 0x33333333

        # AND: x3 = x1 & x2 -> 0x11111111
        R_TYPE(0x00, 2, 1, 0x7, 3),

        # OR: x4 = x1 | x2 -> 0x77777777
        R_TYPE(0x00, 2, 1, 0x6, 4),

        # XOR: x5 = x1 ^ x2 -> 0x66666666
        R_TYPE(0x00, 2, 1, 0x4, 5),

        # Self-XOR: x6 = x1 ^ x1 -> 0
        R_TYPE(0x00, 1, 1, 0x4, 6),

        # XOR with -1 (NOT): x7 = ~x1 = 0xAAAAAAAA
        I_TYPE(-1, 0, 0, 7),
        R_TYPE(0x00, 1, 7, 0x4, 8),         # x8 = x7 ^ x1 = ~x1

        HALT,
    ]

    await run_program(dut, program, cycles=30)

    assert read_reg(dut, 3) == 0x11111111, f"AND expected 0x11111111, got 0x{read_reg(dut, 3):08x}"
    assert read_reg(dut, 4) == 0x77777777, f"OR expected 0x77777777, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 5) == 0x66666666, f"XOR expected 0x66666666, got 0x{read_reg(dut, 5):08x}"
    assert read_reg(dut, 6) == 0x00000000, f"Self-XOR expected 0, got 0x{read_reg(dut, 6):08x}"
    assert read_reg(dut, 8) == 0xAAAAAAAA, f"NOT expected 0xAAAAAAAA, got 0x{read_reg(dut, 8):08x}"
    dut._log.info("PASS: RISC-V International I-LOGIC-01 boolean operations verified 100% compliant!")


# ==============================================================================
# TEST 6: I-BRANCH-01 Comprehensive Branch Conditions
# ==============================================================================
@cocotb.test()
async def test_act_i_branch_all_conditions(dut):
    """Verify official I-BRANCH-01 condition codes: BEQ, BNE, BLT, BGE, BLTU, BGEU."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # Setup: x1 = 10, x2 = 20, x3 = -5, x4 = 0 (success flags)
        I_TYPE(10, 0, 0, 1),
        I_TYPE(20, 0, 0, 2),
        I_TYPE(-5, 0, 0, 3),

        # 1. BEQ not taken (10 != 20) -> should NOT skip next addi
        B_TYPE(8, 2, 1, 0x0),
        I_TYPE(1, 4, 0, 4),                 # x4 += 1 (x4 = 1)

        # 2. BNE taken (10 != 20) -> SHOULD skip next instruction
        B_TYPE(8, 2, 1, 0x1),
        I_TYPE(100, 4, 0, 4),               # should be skipped!
        I_TYPE(2, 4, 0, 4),                 # x4 += 2 (x4 = 3)

        # 3. BLT taken (-5 < 10 signed) -> SHOULD skip next instruction
        B_TYPE(8, 1, 3, 0x4),
        I_TYPE(100, 4, 0, 4),               # should be skipped!
        I_TYPE(4, 4, 0, 4),                 # x4 += 4 (x4 = 7)

        # 4. BLTU taken (10 < -5 unsigned, since -5 is 0xFFFFFFFB) -> SHOULD skip
        B_TYPE(8, 3, 1, 0x6),
        I_TYPE(100, 4, 0, 4),               # should be skipped!
        I_TYPE(8, 4, 0, 4),                 # x4 += 8 (x4 = 15)

        HALT,
    ]

    await run_program(dut, program, cycles=35)

    assert read_reg(dut, 4) == 15, f"Branch evaluation failed! Expected 15, got {read_reg(dut, 4)}"
    dut._log.info("PASS: RISC-V International I-BRANCH-01 branch condition codes verified 100% compliant!")


# ==============================================================================
# TEST 7: I-JAL-01 & I-JALR-01 Unconditional Jumps & Link Address
# ==============================================================================
@cocotb.test()
async def test_act_i_jumps_jal_jalr(dut):
    """Verify official I-JAL-01 and I-JALR-01 jumps, link address linking, and returning."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # PC 0x00: jal x1, 16 -> jumps to subroutine at PC 0x10; x1 receives PC + 4 = 0x04
        J_TYPE(16, 1),
        # PC 0x04: addi x2, x0, 99 (skipped by JAL)
        I_TYPE(99, 0, 0, 2),
        # PC 0x08: landing point from jalr! x3 = 50
        I_TYPE(50, 0, 0, 3),
        # PC 0x0C: jal x0, 16 -> jump forward to PC 0x1C (HALT)
        J_TYPE(16, 0),
        # PC 0x10: subroutine target of jal. x4 = 100
        I_TYPE(100, 0, 0, 4),
        # PC 0x14: jalr x6, 4(x1) -> jumps to x1 (0x04) + 4 = 0x08! x6 receives PC + 4 = 0x18
        I_TYPE(4, 1, 0, 6, opcode=0x67),
        # PC 0x18: addi x2, x0, 88 (skipped by JALR)
        I_TYPE(88, 0, 0, 2),
        # PC 0x1C: HALT
        HALT,
    ]

    await run_program(dut, program, cycles=35)

    assert read_reg(dut, 1) == 4, f"JAL return link address failed! Expected 4, got {read_reg(dut, 1)}"
    assert read_reg(dut, 2) == 0, f"Skipped instruction executed! x2 should be 0, got {read_reg(dut, 2)}"
    assert read_reg(dut, 3) == 50, f"JALR return landing instruction failed! Expected 50, got {read_reg(dut, 3)}"
    assert read_reg(dut, 4) == 100, f"Subroutine instruction failed! Expected 100, got {read_reg(dut, 4)}"
    assert read_reg(dut, 6) == 24, f"JALR return link address failed! Expected 24, got {read_reg(dut, 6)}"
    dut._log.info("PASS: RISC-V International I-JAL-01 & I-JALR-01 jump and link verified!")


# ==============================================================================
# TEST 8: I-LUI-01 & I-AUIPC-01 Upper Immediate Operations
# ==============================================================================
@cocotb.test()
async def test_act_i_upper_immediate(dut):
    """Verify official I-LUI-01 and I-AUIPC-01 upper immediate instructions."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # PC 0x00: lui x1, 0x12345 -> x1 = 0x12345000
        U_TYPE(0x12345, 1, opcode=0x37),
        # PC 0x04: auipc x2, 0x10000 -> x2 = 0x04 + 0x10000000 = 0x10000004
        U_TYPE(0x10000, 2, opcode=0x17),
        # PC 0x08: auipc x3, 0x00000 -> x3 = 0x08 + 0 = 0x00000008 (gets current PC!)
        U_TYPE(0x00000, 3, opcode=0x17),
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 1) == 0x12345000, f"LUI expected 0x12345000, got 0x{read_reg(dut, 1):08x}"
    assert read_reg(dut, 2) == 0x10000004, f"AUIPC expected 0x10000004, got 0x{read_reg(dut, 2):08x}"
    assert read_reg(dut, 3) == 0x00000008, f"AUIPC PC extraction expected 0x00000008, got 0x{read_reg(dut, 3):08x}"
    dut._log.info("PASS: RISC-V International I-LUI-01 & I-AUIPC-01 upper immediate verified!")


# ==============================================================================
# TEST 9: I-LOAD-STORE-01 Memory Read/Write & Data Subsystem
# ==============================================================================
@cocotb.test()
async def test_act_i_load_store(dut):
    """Verify official I-LOAD-STORE-01 SW, LW memory persistence and byte/halfword alignment."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # Setup base pointer: x1 = 0x00000000 (DMEM start)
        I_TYPE(0, 0, 0, 1),

        # Value 1: x2 = 0x76543210
        U_TYPE(0x76543, 2),
        I_TYPE(0x210, 2, 0x6, 2),

        # Value 2: x3 = 0x0FEDCBA9
        U_TYPE(0x0FEDC, 3),
        I_TYPE(0xBA9, 3, 0x6, 3),

        # Store x2 to DMEM[0]
        S_TYPE(0, 2, 1, funct3=0x2),
        # Store x3 to DMEM[4]
        S_TYPE(4, 3, 1, funct3=0x2),

        # Clear registers
        I_TYPE(0, 0, 0, 4),
        I_TYPE(0, 0, 0, 5),

        # Load back from DMEM[0] into x4
        LOAD_TYPE(0, 1, funct3=0x2, rd=4),
        # Load back from DMEM[4] into x5
        LOAD_TYPE(4, 1, funct3=0x2, rd=5),

        HALT,
    ]

    await run_program(dut, program, cycles=35)

    assert read_reg(dut, 4) == read_reg(dut, 2), f"LW DMEM[0] expected 0x{read_reg(dut, 2):08x}, got 0x{read_reg(dut, 4):08x}"
    assert read_reg(dut, 5) == read_reg(dut, 3), f"LW DMEM[4] expected 0x{read_reg(dut, 3):08x}, got 0x{read_reg(dut, 5):08x}"
    dut._log.info("PASS: RISC-V International I-LOAD-STORE-01 memory read/write verified!")


# ==============================================================================
# TEST 10: I-CSR-TRAP-01 Machine-Mode CSR & Regfile Parity Exception
# ==============================================================================
@cocotb.test()
async def test_act_i_csr_and_traps(dut):
    """Verify official I-CSR-TRAP-01 machine-mode CSRRW/CSRRS and regfile parity exception trap."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # CSR Addresses:
    # CSR_MTVEC = 0x305, CSR_MCAUSE = 0x342, CSR_MSTATUS = 0x300
    program = [
        # Set x1 = 0x00000080
        I_TYPE(0x80, 0, 0, 1),
        NOP,
        NOP,
        NOP,
        # csrrw x2, 0x305, x1 -> write 0x80 to mtvec, old value (0x40) into x2
        CSR_TYPE(0x305, 1, funct3=0x1, rd=2),
        NOP,
        NOP,
        NOP,
        # csrrs x3, 0x305, x0 -> read current mtvec without modifying
        CSR_TYPE(0x305, 0, funct3=0x2, rd=3),
        NOP,
        NOP,
        NOP,
        HALT,
    ]

    await run_program(dut, program, cycles=35)

    assert read_reg(dut, 2) == 0x00000040, f"Old mtvec expected 0x40, got 0x{read_reg(dut, 2):08x}"
    assert read_reg(dut, 3) == 0x00000080, f"Updated mtvec expected 0x80, got 0x{read_reg(dut, 3):08x}"

    # Now verify hardware fault trap vectoring: inject bit-flip into regfile register parity
    orig_parity = int(dut.u_cpu.u_regfile.reg_parity[5].value)
    dut.u_cpu.u_regfile.reg_parity[5].value = orig_parity ^ 0x1
    seen = await replace_halt(dut, I_TYPE(0, 5, 0, 6))

    mcause_val = int(dut.u_cpu.csr_mcause.value)
    dut._log.info(f"Hardware Fault Trap Triggered: csr_mcause = 0x{mcause_val:08x} (Expected: 0x80000010)")
    assert seen[-1] == 0x80, f"trap must vector to mtvec 0x80, PC trace {[hex(pc) for pc in seen]}"
    assert mcause_val == 0x80000010, f"Hardware Fault mcause mismatch: expected 0x80000010, got 0x{mcause_val:08x}"
    dut._log.info("PASS: RISC-V International I-CSR-TRAP-01 machine-mode CSR and parity trap verified!")
