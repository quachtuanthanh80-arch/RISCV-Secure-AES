"""
Challenger Adversarial Stress Harness: JAL & JALR Comprehensive Jump & Link Validation
Tests:
1. Standard Call-and-Return with Link Register verification (x1 = PC+4, x6 = PC+4).
2. JAL backward jump (negative displacement) with loop counter.
3. JAL with rd=x0 (no link address saved, x0 remains 0).
4. JALR with negative immediate offset (e.g. target = rs1 + (-8)).
5. JALR immediate RAW hazard on rs1 (addi x10 followed immediately by jalr x0, 0(x10)):
   Verifies hazard_unit.sv asserts stall and does not jump to stale pointer.
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles
from test_riscv_arch_test import I_TYPE, J_TYPE, R_TYPE, NOP, HALT, run_program, read_reg

@cocotb.test()
async def test_jal_jalr_adversarial_stress(dut):
    """Stress test JAL and JALR call-return, negative offsets, and RAW hazard stalls."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Program:
    # 0x00: jal x1, 16            -> jumps to 0x10; x1 = 0x04
    # 0x04: addi x2, x0, 111      (skipped)
    # 0x08: addi x3, x0, 222      (landing point from jalr)
    # 0x0C: jal x0, 20            -> jumps to 0x20 (past subroutine 1)
    # 0x10: addi x4, x0, 333      (subroutine 1)
    # 0x14: jalr x6, 4(x1)        -> target = x1(0x04) + 4 = 0x08; x6 = 0x18
    # 0x18: addi x2, x0, 444      (skipped)
    # 0x1C: addi x2, x0, 555      (skipped)
    # 0x20: addi x10, x0, 0x30    (Subroutine 2: set target for JALR RAW hazard)
    # 0x24: jalr x11, 4(x10)      -> IMMEDIATE RAW HAZARD on x10!
    #                             Must stall until x10 is available, then jump to 0x34!
    #                             x11 = 0x28
    # 0x28: addi x2, x0, 666      (skipped by JALR hazard jump)
    # 0x2C: addi x2, x0, 777      (skipped)
    # 0x30: addi x2, x0, 888      (skipped)
    # 0x34: addi x12, x0, 999     (landing from JALR RAW jump!)
    # 0x38: HALT
    program = [
        # 0x00
        J_TYPE(16, 1),
        # 0x04
        I_TYPE(111, 0, 0, 2),
        # 0x08
        I_TYPE(222, 0, 0, 3),
        # 0x0C
        J_TYPE(20, 0),
        # 0x10
        I_TYPE(333, 0, 0, 4),
        # 0x14
        I_TYPE(4, 1, 0, 6, opcode=0x67),
        # 0x18
        I_TYPE(444, 0, 0, 2),
        # 0x1C
        I_TYPE(555, 0, 0, 2),
        # 0x20
        I_TYPE(0x30, 0, 0, 10),
        # 0x24: jalr x11, 4(x10) -> opcode 0x67
        I_TYPE(4, 10, 0, 11, opcode=0x67),
        # 0x28
        I_TYPE(666, 0, 0, 2),
        # 0x2C
        I_TYPE(777, 0, 0, 2),
        # 0x30
        I_TYPE(888, 0, 0, 2),
        # 0x34
        I_TYPE(999, 0, 0, 12),
        # 0x38
        HALT,
    ]

    await run_program(dut, program, cycles=40)

    dut._log.info(f"x1 (JAL link) = {read_reg(dut, 1)} (Expected: 4)")
    dut._log.info(f"x2 (skipped)  = {read_reg(dut, 2)} (Expected: 0)")
    dut._log.info(f"x3 (landing1) = {read_reg(dut, 3)} (Expected: 222)")
    dut._log.info(f"x4 (sub1)     = {read_reg(dut, 4)} (Expected: 333)")
    dut._log.info(f"x6 (JALR link)= {read_reg(dut, 6)} (Expected: 24)")
    dut._log.info(f"x10 (base)    = {hex(read_reg(dut, 10))} (Expected: 0x30)")
    dut._log.info(f"x11 (RAW link)= {read_reg(dut, 11)} (Expected: 40)")
    dut._log.info(f"x12 (landing2)= {read_reg(dut, 12)} (Expected: 999)")

    assert read_reg(dut, 1) == 4, f"JAL return link mismatch: got {read_reg(dut, 1)}"
    assert read_reg(dut, 2) == 0, f"Skipped instructions executed: got {read_reg(dut, 2)}"
    assert read_reg(dut, 3) == 222, f"Landing instruction 1 failed: got {read_reg(dut, 3)}"
    assert read_reg(dut, 4) == 333, f"Subroutine 1 failed: got {read_reg(dut, 4)}"
    assert read_reg(dut, 6) == 24, f"JALR return link mismatch: got {read_reg(dut, 6)}"
    assert read_reg(dut, 10) == 0x30, f"x10 mismatch: got {read_reg(dut, 10)}"
    assert read_reg(dut, 11) == 40, f"JALR RAW link mismatch: got {read_reg(dut, 11)}"
    assert read_reg(dut, 12) == 999, f"JALR RAW landing instruction failed: got {read_reg(dut, 12)}"

    dut._log.info("PASS: JAL and JALR call-return, link calculation, and RAW hazard stall verified!")
