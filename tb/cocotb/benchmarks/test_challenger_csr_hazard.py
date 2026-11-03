"""
Challenger Adversarial Stress Harness: CSR RAW Hazard & Pipeline Timing
Tests behavior of CSRRW with 0, 1, 2, 3 NOPs following an ADDI write.
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles
from test_riscv_arch_test import I_TYPE, CSR_TYPE, NOP, HALT, run_program, read_reg

@cocotb.test()
async def test_csr_hazard_timing_sweep(dut):
    """Stress test CSR RAW hazard with varying NOP delays."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Case A: 0 NOPs between ADDI and CSRRW
    program_0_nop = [
        I_TYPE(0x80, 0, 0, 1),              # addi x1, x0, 0x80
        CSR_TYPE(0x305, 1, funct3=0x1, rd=2),# csrrw x2, mtvec, x1 (immediate read of x1)
        NOP, NOP, NOP,
        CSR_TYPE(0x305, 0, funct3=0x2, rd=3),# csrrs x3, mtvec, x0
        HALT,
    ]
    await run_program(dut, program_0_nop, cycles=30)
    x1_val = read_reg(dut, 1)
    mtvec_0_nop = read_reg(dut, 3)
    dut._log.info(f"[0 NOP] x1={hex(x1_val)}, mtvec={hex(mtvec_0_nop)}")

    # Case B: 1 NOP between ADDI and CSRRW
    program_1_nop = [
        I_TYPE(0x80, 0, 0, 1),
        NOP,
        CSR_TYPE(0x305, 1, funct3=0x1, rd=2),
        NOP, NOP, NOP,
        CSR_TYPE(0x305, 0, funct3=0x2, rd=3),
        HALT,
    ]
    await run_program(dut, program_1_nop, cycles=30)
    mtvec_1_nop = read_reg(dut, 3)
    dut._log.info(f"[1 NOP] mtvec={hex(mtvec_1_nop)}")

    # Case C: 2 NOPs between ADDI and CSRRW
    program_2_nop = [
        I_TYPE(0x80, 0, 0, 1),
        NOP, NOP,
        CSR_TYPE(0x305, 1, funct3=0x1, rd=2),
        NOP, NOP, NOP,
        CSR_TYPE(0x305, 0, funct3=0x2, rd=3),
        HALT,
    ]
    await run_program(dut, program_2_nop, cycles=30)
    mtvec_2_nop = read_reg(dut, 3)
    dut._log.info(f"[2 NOP] mtvec={hex(mtvec_2_nop)}")

    # Case D: 3 NOPs between ADDI and CSRRW (as remediated in ACT)
    program_3_nop = [
        I_TYPE(0x80, 0, 0, 1),
        NOP, NOP, NOP,
        CSR_TYPE(0x305, 1, funct3=0x1, rd=2),
        NOP, NOP, NOP,
        CSR_TYPE(0x305, 0, funct3=0x2, rd=3),
        HALT,
    ]
    await run_program(dut, program_3_nop, cycles=30)
    mtvec_3_nop = read_reg(dut, 3)
    dut._log.info(f"[3 NOP] mtvec={hex(mtvec_3_nop)}")

    # Assertions to confirm exact hazard boundaries:
    assert mtvec_0_nop == 0x00, f"Expected stale 0x00 for 0 NOPs, got {hex(mtvec_0_nop)}"
    assert mtvec_1_nop == 0x00, f"Expected stale 0x00 for 1 NOP, got {hex(mtvec_1_nop)}"
    assert mtvec_2_nop == 0x80, f"Expected forwarded 0x80 for 2 NOPs, got {hex(mtvec_2_nop)}"
    assert mtvec_3_nop == 0x80, f"Expected retired 0x80 for 3 NOPs, got {hex(mtvec_3_nop)}"
    dut._log.info("Adversarial CSR Hazard Timing Sweep successfully proved pipeline behavior!")
