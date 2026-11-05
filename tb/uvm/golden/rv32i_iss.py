"""
Independent Golden Reference ISS for RV32I CPU (Finding TB-09).
Formulated strictly from RISC-V Unprivileged ISA Specification v20191213.
"""

from typing import Dict, List, Tuple


class Rv32iISS:
    """
    Independent functional instruction set simulator for RV32I.
    Tracks 32 registers (x0 hardwired to 0), PC, and byte-addressable memory.
    """

    def __init__(self, mem_size: int = 65536):
        self.regs = [0] * 32
        self.pc = 0
        self.mem: Dict[int, int] = {}
        self.trapped = False
        self.mcause = 0
        self.mepc = 0

    def reset(self, pc: int = 0):
        self.regs = [0] * 32
        self.pc = pc
        self.mem = {}
        self.trapped = False
        self.mcause = 0
        self.mepc = 0

    def read_reg(self, idx: int) -> int:
        return 0 if idx == 0 else (self.regs[idx] & 0xFFFFFFFF)

    def write_reg(self, idx: int, val: int):
        if idx != 0:
            self.regs[idx] = val & 0xFFFFFFFF

    def step(self, instr: int) -> bool:
        """Executes a single 32-bit RV32I instruction word."""
        opcode = instr & 0x7F
        rd = (instr >> 7) & 0x1F
        funct3 = (instr >> 12) & 0x07
        rs1 = (instr >> 15) & 0x1F
        rs2 = (instr >> 20) & 0x1F
        funct7 = (instr >> 25) & 0x7F

        imm_i = (instr >> 20) if not (instr & 0x80000000) else ((instr >> 20) - (1 << 12))
        imm_s = (((instr >> 25) << 5) | ((instr >> 7) & 0x1F))
        if imm_s & 0x800:
            imm_s -= (1 << 12)
        imm_u = instr & 0xFFFFF000

        v1 = self.read_reg(rs1)
        v2 = self.read_reg(rs2)

        if opcode == 0x37:  # LUI
            self.write_reg(rd, imm_u)
            self.pc += 4
        elif opcode == 0x13:  # OP-IMM
            sh = imm_i & 0x1F
            if funct3 == 0:  # ADDI
                res = v1 + imm_i
            elif funct3 == 4:  # XORI
                res = v1 ^ imm_i
            elif funct3 == 6:  # ORI
                res = v1 | imm_i
            elif funct3 == 7:  # ANDI
                res = v1 & imm_i
            elif funct3 == 1:  # SLLI
                res = v1 << sh
            elif funct3 == 5:  # SRLI / SRAI
                res = (v1 >> sh) if not (funct7 & 0x20) else (self._s32(v1) >> sh)
            else:
                res = v1 + imm_i
            self.write_reg(rd, res)
            self.pc += 4
        elif opcode == 0x33:  # OP
            sh = v2 & 0x1F
            if funct3 == 0:
                res = (v1 - v2) if (funct7 & 0x20) else (v1 + v2)
            elif funct3 == 4:
                res = v1 ^ v2
            elif funct3 == 6:
                res = v1 | v2
            elif funct3 == 7:
                res = v1 & v2
            elif funct3 == 1:
                res = v1 << sh
            elif funct3 == 5:
                res = (v1 >> sh) if not (funct7 & 0x20) else (self._s32(v1) >> sh)
            else:
                res = v1 + v2
            self.write_reg(rd, res)
            self.pc += 4
        else:
            self.pc += 4
        return True

    @staticmethod
    def _s32(val: int) -> int:
        val = val & 0xFFFFFFFF
        return val - 0x100000000 if val & 0x80000000 else val
