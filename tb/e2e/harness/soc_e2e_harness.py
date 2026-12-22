# soc_e2e_harness.py
# Program loading, reset and register/DMEM/AES observation helpers for end-to-end tests of top_module_axi.

from pathlib import Path
from typing import Dict, List, Union

from cocotb.triggers import ClockCycles, RisingEdge, Timer


# ==============================================================================
# 1. RV32I Instruction Assembler Helpers
# ==============================================================================

def R_TYPE(funct7: int, rs2: int, rs1: int, funct3: int, rd: int, opcode: int = 0x33) -> int:
    return (
        ((funct7 & 0x7F) << 25)
        | ((rs2 & 0x1F) << 20)
        | ((rs1 & 0x1F) << 15)
        | ((funct3 & 0x7) << 12)
        | ((rd & 0x1F) << 7)
        | (opcode & 0x7F)
    )


def I_TYPE(imm: int, rs1: int, funct3: int, rd: int, opcode: int = 0x13) -> int:
    return (
        ((imm & 0xFFF) << 20)
        | ((rs1 & 0x1F) << 15)
        | ((funct3 & 0x7) << 12)
        | ((rd & 0x1F) << 7)
        | (opcode & 0x7F)
    )


def S_TYPE(imm: int, rs2: int, rs1: int, funct3: int = 0x2, opcode: int = 0x23) -> int:
    imm11_5 = (imm >> 5) & 0x7F
    imm4_0 = imm & 0x1F
    return (
        (imm11_5 << 25)
        | ((rs2 & 0x1F) << 20)
        | ((rs1 & 0x1F) << 15)
        | ((funct3 & 0x7) << 12)
        | (imm4_0 << 7)
        | (opcode & 0x7F)
    )


def B_TYPE(offset: int, rs2: int, rs1: int, funct3: int, opcode: int = 0x63) -> int:
    imm12 = (offset >> 12) & 0x1
    imm10_5 = (offset >> 5) & 0x3F
    imm4_1 = (offset >> 1) & 0xF
    imm11 = (offset >> 11) & 0x1
    return (
        (imm12 << 31)
        | (imm10_5 << 25)
        | ((rs2 & 0x1F) << 20)
        | ((rs1 & 0x1F) << 15)
        | ((funct3 & 0x7) << 12)
        | (imm4_1 << 8)
        | (imm11 << 7)
        | (opcode & 0x7F)
    )


def U_TYPE(imm: int, rd: int, opcode: int = 0x37) -> int:
    return ((imm & 0xFFFFF) << 12) | ((rd & 0x1F) << 7) | (opcode & 0x7F)


def J_TYPE(offset: int, rd: int, opcode: int = 0x6F) -> int:
    imm20 = (offset >> 20) & 0x1
    imm10_1 = (offset >> 1) & 0x3FF
    imm11 = (offset >> 11) & 0x1
    imm19_12 = (offset >> 12) & 0xFF
    return (
        (imm20 << 31)
        | (imm10_1 << 21)
        | (imm11 << 20)
        | (imm19_12 << 12)
        | ((rd & 0x1F) << 7)
        | (opcode & 0x7F)
    )


# Opcodes & Shorthand Macros
NOP = 0x00000013
HALT = 0x0000006F


def ADDI(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x0, rd, 0x13)


def ADD(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x0, rd, 0x33)


def SUB(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x20, rs2, rs1, 0x0, rd, 0x33)


def AND(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x7, rd, 0x33)


def OR(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x6, rd, 0x33)


def XOR(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x4, rd, 0x33)


def ANDI(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x7, rd, 0x13)


def ORI(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x6, rd, 0x13)


def XORI(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x4, rd, 0x13)


def SLL(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x1, rd, 0x33)


def SRL(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x5, rd, 0x33)


def SRA(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x20, rs2, rs1, 0x5, rd, 0x33)


def SLLI(rd: int, rs1: int, shamt: int) -> int:
    return I_TYPE(shamt & 0x1F, rs1, 0x1, rd, 0x13)


def SRLI(rd: int, rs1: int, shamt: int) -> int:
    return I_TYPE(shamt & 0x1F, rs1, 0x5, rd, 0x13)


def SRAI(rd: int, rs1: int, shamt: int) -> int:
    return I_TYPE((0x20 << 5) | (shamt & 0x1F), rs1, 0x5, rd, 0x13)


def SLT(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x2, rd, 0x33)


def SLTU(rd: int, rs1: int, rs2: int) -> int:
    return R_TYPE(0x00, rs2, rs1, 0x3, rd, 0x33)


def SLTI(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x2, rd, 0x13)


def SLTIU(rd: int, rs1: int, imm: int) -> int:
    return I_TYPE(imm, rs1, 0x3, rd, 0x13)


def SW(rs2: int, offset: int, rs1: int) -> int:
    return S_TYPE(offset, rs2, rs1, 0x2, 0x23)


def SH(rs2: int, offset: int, rs1: int) -> int:
    return S_TYPE(offset, rs2, rs1, 0x1, 0x23)


def SB(rs2: int, offset: int, rs1: int) -> int:
    return S_TYPE(offset, rs2, rs1, 0x0, 0x23)


def LW(rd: int, offset: int, rs1: int) -> int:
    return I_TYPE(offset, rs1, 0x2, rd, 0x03)


def LH(rd: int, offset: int, rs1: int) -> int:
    return I_TYPE(offset, rs1, 0x1, rd, 0x03)


def LB(rd: int, offset: int, rs1: int) -> int:
    return I_TYPE(offset, rs1, 0x0, rd, 0x03)


def LHU(rd: int, offset: int, rs1: int) -> int:
    return I_TYPE(offset, rs1, 0x5, rd, 0x03)


def LBU(rd: int, offset: int, rs1: int) -> int:
    return I_TYPE(offset, rs1, 0x4, rd, 0x03)


def BEQ(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x0, 0x63)


def BNE(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x1, 0x63)


def BLT(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x4, 0x63)


def BGE(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x5, 0x63)


def BLTU(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x6, 0x63)


def BGEU(rs1: int, rs2: int, offset: int) -> int:
    return B_TYPE(offset, rs2, rs1, 0x7, 0x63)


def LUI(rd: int, imm20: int) -> int:
    return U_TYPE(imm20, rd, 0x37)


def AUIPC(rd: int, imm20: int) -> int:
    return U_TYPE(imm20, rd, 0x17)


def JAL(rd: int, offset: int) -> int:
    return J_TYPE(offset, rd, 0x6F)


def JALR(rd: int, rs1: int, offset: int) -> int:
    return I_TYPE(offset, rs1, 0x0, rd, 0x67)


# ==============================================================================
# 2. Opaque-Box SoC E2E Test Harness
# ==============================================================================

class SoCE2EHarness:
    """
    Test driver for top_module_axi.
    """

    def __init__(self, dut):
        self.dut = dut
        self.log = dut._log
        dut.test_mode.value = 0

    async def reset(self, cycles: int = 5):
        """Assert active-low reset synchronously."""
        self.dut.rst_n.value = 0
        for _ in range(cycles):
            await RisingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        await RisingEdge(self.dut.clk)
        self.log.info(f"[E2E Harness] System reset applied for {cycles} cycles")

    async def glitch_reset(self, low_ns: float = 2.0, high_ns: float = 8.0):
        """
        Inject a sub-cycle glitch on rst_n to verify glitch filter behavior.
        """
        self.dut.rst_n.value = 0
        await Timer(low_ns, unit="ns")
        self.dut.rst_n.value = 1
        await Timer(high_ns, unit="ns")
        await RisingEdge(self.dut.clk)
        self.log.info(f"[E2E Harness] Reset glitch pulse injected ({low_ns}ns low)")

    def load_program(self, program: List[int], max_words: int = 64):
        """Direct backdoor initialization of Instruction Memory (IMEM)."""
        for i in range(max_words):
            self.dut.u_cpu.u_imem.RAM[i].value = NOP
        for i, instr in enumerate(program):
            if i < max_words:
                self.dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF
        self.log.info(f"[E2E Harness] Loaded {len(program)} instructions into IMEM")

    def load_hex(self, hex_filepath: Union[str, Path]):
        """Load machine code instructions from a .hex file into IMEM."""
        path = Path(hex_filepath)
        with open(path, "r") as f:
            lines = [
                line.strip()
                for line in f
                if line.strip() and not line.startswith("#") and not line.startswith("//")
            ]
        program = [int(line, 16) for line in lines]
        self.load_program(program)

    def read_reg(self, reg_idx: int) -> int:
        """Read 32-bit value from CPU register file (x0..x31)."""
        return int(self.dut.u_cpu.u_regfile.registers[reg_idx].value)

    def write_reg(self, reg_idx: int, val: int):
        """Direct backdoor write into CPU register file."""
        if reg_idx != 0:
            self.dut.u_cpu.u_regfile.registers[reg_idx].value = val & 0xFFFFFFFF

    def read_dmem_word(self, word_addr: int) -> int:
        """Read 32-bit word from Data Memory RAM."""
        return int(self.dut.u_dmem_axi.u_ram.RAM[word_addr].value)

    def write_dmem_word(self, word_addr: int, val: int):
        """Write 32-bit word into Data Memory RAM."""
        self.dut.u_dmem_axi.u_ram.RAM[word_addr].value = val & 0xFFFFFFFF

    def get_pc(self) -> int:
        """Read current program counter in IF stage."""
        return int(self.dut.u_cpu.PC_IF.value)

    def get_irq(self) -> int:
        """Read top-level SoC IRQ output line."""
        return int(self.dut.irq.value)

    async def run_cycles(self, cycles: int = 50):
        """Advance simulation clock by given number of cycles."""
        await ClockCycles(self.dut.clk, cycles)

    async def run_until_halt_or_timeout(self, max_cycles: int = 200, allow_timeout: bool = False) -> int:
        """
        Run simulation until CPU executes self-loop HALT (JAL x0, 0)
        or max_cycles is reached. Returns cycles elapsed.
        Fixes TB-23: does not falsely halt on bus/load-use stalls, raises on timeout.
        """
        for c in range(max_cycles):
            await RisingEdge(self.dut.clk)
            try:
                instr_id = int(self.dut.u_cpu.Instr_ID.value)
                if instr_id == 0x0000006F:  # HALT (JAL x0, 0)
                    return c
            except (ValueError, TypeError):
                pass
        if allow_timeout:
            return max_cycles
        raise TimeoutError(
            f"CPU execution did not reach HALT (0x0000006F) within {max_cycles} cycles (last PC=0x{self.get_pc():08x})"
        )

    async def wait_for_irq(self, timeout_cycles: int = 50) -> bool:
        """Wait until top-level IRQ line asserts high."""
        for _ in range(timeout_cycles):
            await RisingEdge(self.dut.clk)
            if self.get_irq() == 1:
                return True
        return False

    def aes_state(self) -> Dict[str, int]:
        """Status flags of the AES-256 core."""
        core = self.dut.u_aes256_axi.u_aes_core
        return {name: int(getattr(core, f"{name}_q").value) for name in ("busy", "done", "fault_alert", "retry_occurred")}


# ==============================================================================
# 3. Cocotb Test Runner Helpers
# ==============================================================================

def get_soc_axi_sources(root_dir: Path) -> List[Path]:
    """RTL sources of top_module_axi, SVA checkers included."""
    lines = (root_dir / "rtl" / "filelists" / "sim.f").read_text(encoding="utf-8").splitlines()
    return [root_dir / line.strip() for line in lines if line.strip() and not line.strip().startswith(("//", "#"))]
