"""
soc_e2e_harness.py
=============================================================================
Opaque-Box End-to-End Test Harness & Driver for Fault-Tolerant RISC-V Neural SoC.
Interfaces with top_module_axi / top_module to:
1. Backdoor load instruction memory (IMEM).
2. Apply active-low synchronous resets and sub-cycle glitch stimulus.
3. Observe architectural CPU registers, program counters, and Data Memory (DMEM).
4. Stimulate hardware fault injection (SEU bit-flips, MBU clusters, control glitches).
5. Poll and verify Secure MAC accelerator status and IRQ line.
6. Provide golden reference models (Modulo-3 CED, Matrix Multiplication, MLP, TVLA).
=============================================================================
"""

import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from cocotb_tools.runner import Icarus, get_runner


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
    Opaque-box test driver interfacing with the RISC-V Neural SoC.
    Supports top_module_axi and top_module.
    """

    def __init__(self, dut):
        self.dut = dut
        self.log = dut._log
        self.is_axi = hasattr(dut, "u_dmem_axi")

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
        if self.is_axi:
            return int(self.dut.u_dmem_axi.u_ram.RAM[word_addr].value)
        else:
            return int(self.dut.u_dmem.RAM[word_addr].value)

    def write_dmem_word(self, word_addr: int, val: int):
        """Write 32-bit word into Data Memory RAM."""
        if self.is_axi:
            self.dut.u_dmem_axi.u_ram.RAM[word_addr].value = val & 0xFFFFFFFF
        else:
            self.dut.u_dmem.RAM[word_addr].value = val & 0xFFFFFFFF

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

    def inject_product_fault(self, bit: int = 3, check_active: bool = False):
        """Inject single-bit upset into Secure MAC internal product register."""
        if self.is_axi:
            core = self.dut.u_secure_mac_axi.u_secure_mac_core
        else:
            core = self.dut.u_mac
        try:
            is_active = (int(core.valid_d2.value) == 1)
        except (ValueError, TypeError):
            is_active = False
        if check_active and not is_active:
            self.log.warning(
                f"[E2E Harness] Warning: inject_product_fault invoked while valid_d2==0 (datapath pipeline stage not active!)"
            )
        orig_val = int(core.pipe_product.value)
        core.pipe_product.value = orig_val ^ (1 << bit)
        self.log.info(f"[E2E Harness] Injected bit-flip on pipe_product bit {bit}: 0x{orig_val:x} -> 0x{orig_val ^ (1 << bit):x}")

    def inject_mbu_product_fault(self, mask: int = 0b1100, check_active: bool = False):
        """Inject multi-bit upset into Secure MAC internal product register."""
        if self.is_axi:
            core = self.dut.u_secure_mac_axi.u_secure_mac_core
        else:
            core = self.dut.u_mac
        try:
            is_active = (int(core.valid_d2.value) == 1)
        except (ValueError, TypeError):
            is_active = False
        if check_active and not is_active:
            self.log.warning(
                f"[E2E Harness] Warning: inject_mbu_product_fault invoked while valid_d2==0 (datapath pipeline stage not active!)"
            )
        orig_val = int(core.pipe_product.value)
        core.pipe_product.value = orig_val ^ mask
        self.log.info(f"[E2E Harness] Injected MBU mask 0x{mask:x} on pipe_product: 0x{orig_val:x} -> 0x{orig_val ^ mask:x}")

    def read_mac_status(self) -> Dict[str, int]:
        """Read internal status of Secure MAC core and wrapper."""
        if self.is_axi:
            core = self.dut.u_secure_mac_axi.u_secure_mac_core
            sticky = int(self.dut.u_secure_mac_axi.status_fault_sticky.value)
        else:
            core = self.dut.u_mac
            sticky = 0
        return {
            "valid": int(core.valid.value),
            "fault_detected": int(core.fault_detected.value),
            "rollback": int(core.rollback.value),
            "disagreement": int(core.disagreement.value),
            "sticky_fault": sticky,
            "irq": self.get_irq(),
            "accumulator": int(core.out.value),
            "shadow_accumulator": int(core.shadow_accumulator.value),
        }

    def clear_mac_fault(self):
        """Clear sticky fault register."""
        if self.is_axi:
            self.dut.u_secure_mac_axi.status_fault_sticky.value = 0


# ==============================================================================
# 3. Pure Python Golden Models & Reference Oracles
# ==============================================================================

class MacGoldenModel:
    """
    Authoritative reference model for Secure MAC:
    - INT8 x INT8 signed multiplication
    - 32-bit Accumulation with 16-bit saturated/wrapped storage
    - Modulo-3 Ring-Homomorphic Residue Check
    - Shadow Accumulator Rollback Mechanism
    """

    def __init__(self, out_width: int = 16):
        self.out_width = out_width
        self.shadow_acc = 0
        self.accumulator = 0

    def compute(
        self, a: int, b: int, c: int, fault_injected: bool = False
    ) -> Tuple[int, bool, bool]:
        """
        Compute MAC operation:
        Returns: (result_acc, fault_detected, rollback_asserted)
        """
        # Ensure signed inputs
        a_s = self._to_signed(a, 8)
        b_s = self._to_signed(b, 8)
        c_s = self._to_signed(c, self.out_width)

        # Mathematical product & accumulation
        product = a_s * b_s
        accum = product + c_s

        # Modulo 3 residue calculation
        r_a = (a_s % 3 + 3) % 3
        r_b = (b_s % 3 + 3) % 3
        r_c = (c_s % 3 + 3) % 3
        expected_mod3 = ((r_a * r_b) + r_c) % 3
        actual_mod3 = (accum % 3 + 3) % 3

        disagreement = (expected_mod3 != actual_mod3) or fault_injected

        if disagreement:
            # Fault triggered -> Rollback to shadow
            return self.shadow_acc, True, True
        else:
            self.shadow_acc = accum
            self.accumulator = accum
            return accum, False, False

    @staticmethod
    def _to_signed(val: int, bits: int) -> int:
        mask = (1 << bits) - 1
        val = val & mask
        if val >= (1 << (bits - 1)):
            return val - (1 << bits)
        return val


class MatrixMultiplierGolden:
    """Golden matrix multiplication oracle for Embench-IoT benchmarks."""

    @staticmethod
    def matmult(A: List[List[int]], B: List[List[int]]) -> List[List[int]]:
        N = len(A)
        M = len(B[0])
        K = len(B)
        C = [[0 for _ in range(M)] for _ in range(N)]
        for i in range(N):
            for j in range(M):
                total = 0
                for k in range(K):
                    total += A[i][k] * B[k][j]
                C[i][j] = total
        return C


class TVLAEvaluator:
    """Welch's t-test statistic evaluator for Side-Channel Power Analysis."""

    @staticmethod
    def compute_t_statistic(group_a: List[float], group_b: List[float]) -> float:
        """
        Compute Welch's t-test statistic:
        t = (mean_a - mean_b) / sqrt(var_a / N_a + var_b / N_b)
        """
        n_a = len(group_a)
        n_b = len(group_b)
        if n_a < 2 or n_b < 2:
            return 0.0

        mean_a = sum(group_a) / n_a
        mean_b = sum(group_b) / n_b

        var_a = sum((x - mean_a) ** 2 for x in group_a) / (n_a - 1)
        var_b = sum((x - mean_b) ** 2 for x in group_b) / (n_b - 1)

        denom = math.sqrt((var_a / n_a) + (var_b / n_b))
        if denom == 0.0:
            return 0.0
        return (mean_a - mean_b) / denom


# ==============================================================================
# 4. Cocotb Test Runner Helpers
# ==============================================================================

class IcarusTolerant(Icarus):
    """Icarus runner that tolerates benign non-fatal SystemVerilog warnings and auto-includes headers."""

    def build(self, **kwargs):
        root_dir = Path(__file__).resolve().parents[3]
        inc = root_dir / "rtl" / "include"
        if "includes" in kwargs and kwargs["includes"]:
            if inc not in kwargs["includes"]:
                kwargs["includes"].append(inc)
        else:
            kwargs["includes"] = [inc]
        return super().build(**kwargs)

    def _execute(self, cmds, cwd=None):
        for cmd in cmds:
            self.log.info("Running command %s in directory %s", " ".join(str(c) for c in cmd), cwd)
            proc = subprocess.run(cmd, cwd=cwd, env=self.env, capture_output=True, text=True)
            if proc.stdout:
                print(proc.stdout)
            if proc.stderr:
                print(proc.stderr, file=sys.stderr)
            if proc.returncode != 0:
                has_real_error = any(
                    "error:" in line.lower() and "sorry:" not in line.lower()
                    for line in (proc.stderr or "").split("\n")
                )
                vvp_path = cwd / "sim.vvp" if cwd else None
                if has_real_error or (vvp_path and not vvp_path.exists()):
                    raise subprocess.CalledProcessError(
                        proc.returncode, cmd, output=proc.stdout, stderr=proc.stderr
                    )
                else:
                    self.log.warning(
                        "iverilog returned exit code %d but only warnings found, continuing...",
                        proc.returncode,
                    )


def get_soc_axi_sources(root_dir: Path) -> List[Path]:
    """Return canonical list of SoC RTL sources for top_module_axi."""
    sources = [
        root_dir / "rtl" / "security" / "rst_glitch_filter.sv",
        root_dir / "rtl" / "cpu" / "alu.sv",
        root_dir / "rtl" / "cpu" / "branch_cmp.sv",
        root_dir / "rtl" / "cpu" / "control_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit_sva.sv",
        root_dir / "rtl" / "cpu" / "imem.sv",
        root_dir / "rtl" / "cpu" / "dmem.sv",
        root_dir / "rtl" / "cpu" / "dmem_axi.v",
        root_dir / "rtl" / "cpu" / "instruction_decoder.sv",
        root_dir / "rtl" / "cpu" / "pipe_if_id.sv",
        root_dir / "rtl" / "cpu" / "pipe_id_ex.sv",
        root_dir / "rtl" / "cpu" / "pipe_ex_mem.sv",
        root_dir / "rtl" / "cpu" / "pipe_mem_wb.sv",
        root_dir / "rtl" / "cpu" / "regfile.sv",
        root_dir / "rtl" / "cpu" / "riscv_cpu.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master_sva.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master.v",
        root_dir / "rtl" / "bus" / "axi_interconnect_sva.sv",
        root_dir / "rtl" / "bus" / "axi_interconnect_1m2s.v",
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        root_dir / "rtl" / "mac" / "secure_mac_axi.v",
        root_dir / "rtl" / "top" / "top_module_axi.v",
    ]
    for src in sources:
        assert src.exists(), f"Source file does not exist: {src}"
    return sources
