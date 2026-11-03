"""
Challenger Adversarial Stress Harness: Parity Fault Trap & rs1 Active Read
Tests:
1. Parity error on x5 while CPU executes HALT (JAL) -> NO trap (mcause == 0)
2. Parity error on x5 while CPU loops on BEQ reading x4 -> NO trap (mcause == 0)
3. Parity error on x5 while CPU executes instruction reading x5 -> TRAP FIRES (mcause == 0x80000010)
4. Vectored PC jumps to mtvec (0x40)
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles
from test_riscv_arch_test import I_TYPE, B_TYPE, NOP, HALT, run_program, read_reg

@cocotb.test()
async def test_parity_trap_adversarial_active_read(dut):
    """Adversarially verify parity trap fires ONLY when rs1 is actively read."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    program = [
        # Set x5 = 0x55
        I_TYPE(0x55, 0, 0, 5),
        # Set x4 = 0x44
        I_TYPE(0x44, 0, 0, 4),
        NOP, NOP, NOP,
        HALT,
    ]

    await run_program(dut, program, cycles=25)

    assert read_reg(dut, 5) == 0x55
    assert read_reg(dut, 4) == 0x44
    assert int(dut.u_cpu.csr_mcause.value) == 0, "mcause should be 0 before injection"

    # Step 1: Inject bit-flip into reg_parity[5]
    orig_parity = int(dut.u_cpu.u_regfile.reg_parity[5].value)
    dut.u_cpu.u_regfile.reg_parity[5].value = orig_parity ^ 0x1
    dut._log.info(f"Flipped reg_parity[5]: 0x{orig_parity:x} -> 0x{orig_parity ^ 1:x}")

    # Let CPU run for 5 cycles while looping on HALT (which does not use rs1)
    await ClockCycles(dut.clk, 5)
    mcause_halt = int(dut.u_cpu.csr_mcause.value)
    dut._log.info(f"HALT loop mcause: 0x{mcause_halt:08x} (Expected: 0x00000000)")
    assert mcause_halt == 0, f"Trap fired unexpectedly on HALT! mcause={hex(mcause_halt)}"

    # Step 2: Overwrite HALT loop with a loop reading x4: beq x4, x4, 0
    curr_word = int(dut.u_cpu.PC_IF.value) >> 2
    dut.u_cpu.u_imem.RAM[curr_word & 0x3F].value = B_TYPE(0, 4, 4, 0x0) # loops reading x4
    await ClockCycles(dut.clk, 6)
    mcause_read_x4 = int(dut.u_cpu.csr_mcause.value)
    dut._log.info(f"Read x4 loop mcause: 0x{mcause_read_x4:08x} (Expected: 0x00000000)")
    assert mcause_read_x4 == 0, f"Trap fired unexpectedly when reading x4! mcause={hex(mcause_read_x4)}"

    # Step 3: Now overwrite loop with an instruction reading x5: addi x6, x5, 0
    curr_word = int(dut.u_cpu.PC_IF.value) >> 2
    dut.u_cpu.u_imem.RAM[curr_word & 0x3F].value = I_TYPE(0, 5, 0, 6) # reads x5!
    await ClockCycles(dut.clk, 4)
    mcause_read_x5 = int(dut.u_cpu.csr_mcause.value)
    dut._log.info(f"Read x5 instruction mcause: 0x{mcause_read_x5:08x} (Expected: 0x80000010)")
    assert mcause_read_x5 == 0x80000010, f"Trap failed to fire on reading x5! mcause={hex(mcause_read_x5)}"

    # Step 4: Verify PC vectoring to mtvec (default 0x40)
    pc_val = int(dut.u_cpu.PC_IF.value)
    dut._log.info(f"Trap vectored PC_IF: 0x{pc_val:08x} (mtvec default = 0x40)")
    assert pc_val == 0x40, f"PC did not vector to mtvec (0x40): got {hex(pc_val)}"

    dut._log.info("ALL ADVERSARIAL PARITY TRAP CHECKS PASSED EMPIRICALLY!")
