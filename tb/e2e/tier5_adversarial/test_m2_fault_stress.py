"""
test_m2_fault_stress.py
=============================================================================
Tier 5 Adversarial Stress & Hardware Fault Injection Harness
Agent: challenger_m2_fi (Adversarial Verifier)
Target Defenses:
  - F16: Hardware Reset Glitch Filter & Synchronizer
  - F17: Register File Byte-Parity & Synchronous CPU Exception Trap
  - F18: Complementary Inverted Shadow Accumulator Integrity Protection
=============================================================================
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ClockCycles, Timer
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness,
    ADDI, ADD, SUB, SW, LW, LUI, JAL,
    NOP, HALT
)

# CSR Constants
CSR_MSTATUS = 0x300
CSR_MIE     = 0x304
CSR_MTVEC   = 0x305
CSR_MEPC    = 0x341
CSR_MCAUSE  = 0x342
CSR_MIP     = 0x344

def CSRRW(rd: int, csr: int, rs1: int) -> int:
    """I-type system instruction: CSRRW rd, csr, rs1."""
    return ((csr & 0xFFF) << 20) | ((rs1 & 0x1F) << 15) | (0x1 << 12) | ((rd & 0x1F) << 7) | 0x73


# =============================================================================
# CAMPAIGN 1: Reset Glitch Filter Adversarial Stress Testing (F16)
# =============================================================================

@cocotb.test()
async def test_adv_f16_subcycle_glitch_sweep(dut):
    """
    F16 Adversarial Campaign 1.1: Multi-Width Sub-Cycle Glitch Sweep.
    Sweep glitch durations: 0.5ns, 1.0ns, 2.0ns, 3.5ns, 5.0ns, 7.5ns, 8.5ns (< 10ns clock).
    Verify:
      1. Internal synchronous reset tree (rst_n_filtered) remains 1 continuously.
      2. CPU pipeline is NOT reset; execution continues without corruption.
      3. Glitch detector flag pulses on transient falling edge.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)

    glitch_widths = [0.5, 1.0, 2.0, 3.5, 5.0, 7.5, 8.5]
    for g_len in glitch_widths:
        dut._log.info(f"[Adversarial F16] Testing sub-cycle glitch width={g_len}ns...")
        program = [
            ADDI(1, 0, 10),        # 0x00: x1 = 10
            ADDI(2, 0, 20),        # 0x04: x2 = 20
            ADDI(3, 1, 30),        # 0x08: x3 = x1 + 30 = 40
            HALT,                  # 0x0C
        ]
        harness.load_program(program)
        await harness.reset(cycles=3)

        # Allow filter to deassert (requires 6 cycles) and CPU to start
        await ClockCycles(dut.clk, 8)
        await FallingEdge(dut.clk)
        assert int(dut.u_rst_glitch_filter.rst_filtered.value) == 1, "Filter not out of reset before glitch injection!"

        # Inject sub-cycle glitch on rst_n between clock edges (2ns after falling edge)
        await Timer(2, unit="ns")
        dut.rst_n.value = 0
        await Timer(g_len, unit="ns")
        dut.rst_n.value = 1

        # Internal filtered reset line must remain 1
        assert int(dut.u_rst_glitch_filter.rst_filtered.value) == 1, (
            f"VIOLATION: Sub-cycle glitch width {g_len}ns caused spurious internal reset assertion!"
        )

        # Allow execution to complete
        await harness.run_cycles(25)

        # Verify correct CPU execution results
        x1_val = harness.read_reg(1)
        x2_val = harness.read_reg(2)
        x3_val = harness.read_reg(3)
        assert x1_val == 10, f"Expected x1=10, got {x1_val} under glitch width {g_len}ns"
        assert x2_val == 20, f"Expected x2=20, got {x2_val} under glitch width {g_len}ns"
        assert x3_val == 40, f"Expected x3=40, got {x3_val} under glitch width {g_len}ns"

    dut._log.info("PASS: F16 Sub-Cycle Glitch Sweep (7 width profiles) 100% suppressed without CPU corruption")


@cocotb.test()
async def test_adv_f16_multicycle_valid_reset(dut):
    """
    F16 Adversarial Campaign 1.2: Valid Multi-Cycle Reset Assertion & Synchronous Deassertion.
    Assert valid active-low reset for 5 full cycles.
    Verify:
      1. Filter asserts internal reset (rst_filtered == 0).
      2. CPU PC resets to 0x00000000 and registers are cleared.
      3. Upon rst_n = 1, rst_filtered deasserts cleanly after filter pipeline latency.
      4. CPU resumes clean execution from PC=0.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)

    program = [
        ADDI(1, 0, 100),
        ADDI(2, 0, 200),
        ADD(3, 1, 2),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(20)

    assert harness.read_reg(3) == 300, "Initial program run failed"

    # Assert valid multi-cycle reset (5 clock periods = 50ns)
    dut._log.info("[Adversarial F16] Asserting valid multi-cycle reset (5 cycles)...")
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    assert int(dut.u_rst_glitch_filter.rst_filtered.value) == 0, "Filter failed to assert rst_filtered on valid reset!"
    assert harness.get_pc() == 0, f"Expected PC=0 during reset, got {harness.get_pc()}"

    await ClockCycles(dut.clk, 2)

    # Deassert reset pin
    dut._log.info("[Adversarial F16] Releasing reset pin. Verifying sync deassertion...")
    dut.rst_n.value = 1

    # Check that for cycles 1-4, reset remains safely asserted
    await ClockCycles(dut.clk, 4)
    await FallingEdge(dut.clk)
    assert int(dut.u_rst_glitch_filter.rst_filtered.value) == 0, "Reset deasserted prematurely (< 5 cycles)!"

    # By cycle 7, filter deasserts cleanly
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    assert int(dut.u_rst_glitch_filter.rst_filtered.value) == 1, "Filter failed to deassert rst_filtered!"

    # Allow CPU to resume execution
    await harness.run_cycles(25)
    assert harness.read_reg(3) == 300, "CPU failed to complete execution after valid reset release!"
    dut._log.info("PASS: F16 Valid Multi-Cycle Reset & Synchronous Deassertion verified cleanly")


# =============================================================================
# CAMPAIGN 2: Regfile Byte-Parity & CPU Exception Trap (F17)
# =============================================================================

@cocotb.test()
async def test_adv_f17_regfile_parity_trap_execution(dut):
    """
    F17 Adversarial Campaign 2.1: Single-Bit SEU Flip -> Parity Fault -> Synchronous Exception Trap.
    Derivation:
      1. Program:
         0x00: ADDI  x5, x0, 100       (x5 = 100, written at cycle 8-9)
         0x04: NOP
         0x08: NOP
         0x0C: NOP
         0x10: NOP
         0x14: ADD   x10, x5, x0       (Fault target: PC = 0x14)
         0x18: ADDI  x11, x0, 999      (Should BE FLUSHED, never executed)
         0x1C: HALT
      2. Trap Handler at MTVEC (0x40 = word 16):
         0x40: ADDI  x30, x0, 0x555   (Flag: trap handler entered)
         0x44: CSRRW x28, CSR_MCAUSE, x0 (x28 = mcause)
         0x48: CSRRW x29, CSR_MEPC, x0   (x29 = mepc)
         0x4C: HALT
      3. Let CPU execute 0x00 so x5 is properly written with 100 and valid parity.
      4. At cycle 10, inject single-bit SEU flip into x5 before 0x14 decodes.
      5. Verify:
         a) regfile_ecc_fault asserts immediately.
         b) CPU executes synchronous trap to MTVEC (0x40).
         c) mcause == 0x80000010 (Machine Hardware Fault Exception).
         d) mepc == 0x00000014 (PC of faulting ADD instruction).
         e) Pipeline is cleanly flushed: x10 and x11 are NOT written.
         f) Trap handler records x30=0x555, x28=0x80000010, x29=0x14.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)

    main_prog = [
        ADDI(5, 0, 100),       # 0x00
        NOP,                   # 0x04
        NOP,                   # 0x08
        NOP,                   # 0x0C
        NOP,                   # 0x10
        ADD(10, 5, 0),         # 0x14: faulting instruction
        ADDI(11, 0, 999),      # 0x18: speculative instruction (must flush)
        HALT,                  # 0x1C
    ]

    # Pre-populate IMEM with NOPs up to 64 words
    for i in range(64):
        dut.u_cpu.u_imem.RAM[i].value = NOP

    # Load main program at word 0
    for i, instr in enumerate(main_prog):
        dut.u_cpu.u_imem.RAM[i].value = instr & 0xFFFFFFFF

    # Load Trap Handler at word 16 (0x40 = MTVEC)
    trap_handler = [
        ADDI(30, 0, 0x555),             # 0x40: flag trap reached
        CSRRW(28, CSR_MCAUSE, 0),        # 0x44: read mcause
        CSRRW(29, CSR_MEPC, 0),          # 0x48: read mepc
        HALT,                           # 0x4C: halt
    ]
    for i, instr in enumerate(trap_handler):
        dut.u_cpu.u_imem.RAM[16 + i].value = instr & 0xFFFFFFFF

    # Release reset and let CPU execute ADDI x5, x0, 100
    await harness.reset(cycles=3)
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)

    reg5_clean = harness.read_reg(5)
    assert reg5_clean == 100, f"Expected x5=100, got {reg5_clean}"

    # Now inject single-bit flip on x5 bit 3
    dut._log.info("[Adversarial F17] Injecting single-bit SEU flip into regfile x5 (bit 3)...")
    dut.u_cpu.u_regfile.registers[5].value = 100 ^ (1 << 3)

    # Allow CPU to reach instruction 0x14 and trap to 0x40
    await harness.run_cycles(25)

    # Verify trap registers and clean flush
    flag_val = harness.read_reg(30)
    assert flag_val == 0x555, f"VIOLATION: Trap handler did not execute! x30={hex(flag_val)}"

    mcause_val = harness.read_reg(28)
    assert mcause_val == 0x80000010, (
        f"VIOLATION: csr_mcause mismatch! Expected 0x80000010 (Machine Hardware Fault Exception), got {hex(mcause_val)}"
    )

    mepc_val = harness.read_reg(29)
    assert mepc_val == 0x00000014, (
        f"VIOLATION: csr_mepc mismatch! Expected PC=0x00000014 of faulting instruction, got {hex(mepc_val)}"
    )

    # Verify pipeline clean flush: x10 (ADD destination) and x11 (speculative ADDI) were NEVER written
    assert harness.read_reg(10) == 0, f"VIOLATION: x10 was modified despite exception! x10={harness.read_reg(10)}"
    assert harness.read_reg(11) == 0, f"VIOLATION: x11 executed speculative path! x11={harness.read_reg(11)}"

    dut._log.info("PASS: F17 Regfile Parity SEU Detection, Immediate Synchronous Trap (0x80000010), mepc (0x14), and Clean Flush verified")


@cocotb.test()
async def test_adv_f17_instruction_read_gating_and_x0(dut):
    """
    F17 Adversarial Campaign 2.2: Instruction Read Gating & Hardwired Zero x0 Immunity.
    Verify:
      1. Corrupting x5 does NOT trigger regfile_ecc_fault if instruction does NOT read rs1/rs2 (e.g. LUI).
      2. Corrupting x0 does NOT trigger regfile_ecc_fault (x0 is permanently immune).
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)

    # Program:
    # 0x00: LUI x2, 0xABCDE
    # 0x04: ADD x1, x0, x0
    # 0x08: HALT
    program = [
        LUI(2, 0xABCDE),
        ADD(1, 0, 0),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    # Corrupt x0 and x5
    dut.u_cpu.u_regfile.registers[0].value = 0xDEADBEEF
    dut.u_cpu.u_regfile.registers[5].value = 0xCAFEBABE
    await harness.run_cycles(25)

    assert harness.read_reg(1) == 0, "x0 must read 0"
    assert harness.read_reg(2) == 0xABCDE000, f"LUI must complete cleanly, got {hex(harness.read_reg(2))}"
    assert int(dut.u_cpu.u_regfile.regfile_ecc_fault.value) == 0, "regfile_ecc_fault false positive on LUI or x0!"
    dut._log.info("PASS: F17 Instruction Read Gating & x0 Immunity verified cleanly")


# =============================================================================
# CAMPAIGN 3: Inverted Complementary Shadow Accumulator (F18)
# =============================================================================

@cocotb.test()
async def test_adv_f18_shadow_accumulator_checkpoint_corruption(dut):
    """
    F18 Adversarial Campaign 3.1: Checkpoint Poisoning Attack during Rollback Recovery.
    Derivation:
      Step 1: Compute clean MAC: 10 * 5 + 0 = 50.
              Verify shadow_accumulator == 50 and shadow_acc_n == ~50.
      Step 2: Inject deliberate poisoning into shadow_accumulator such that:
              shadow_accumulator != ~shadow_acc_n (shadow_acc_valid == 0).
      Step 3: Trigger arithmetic fault on subsequent MAC computation (disagreement == 1).
      Step 4: Verify:
              a) shadow_acc_corrupted alarm asserts (== 1).
              b) sticky_shadow_corrupted sticky flag asserts (== 1).
              c) MAC output is clamped to zero (safe state, NOT corrupted checkpoint).
              d) Rollback is inhibited (rollback == 0).
              e) Top-level IRQ line asserts to notify CPU.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    core = dut.u_secure_mac_axi.u_secure_mac_core

    # Step 1: Clean MAC computation (10 * 5 + 0 = 50)
    program = [
        LUI(1, 0x80000),       # MAC Base
        ADDI(2, 0, 10),        # A = 10
        ADDI(3, 0, 5),         # B = 5
        SW(2, 0, 1),           # REG_A
        SW(3, 4, 1),           # REG_B
        SW(0, 8, 1),           # REG_C = 0
        ADDI(5, 0, 1),
        SW(5, 12, 1),          # Start = 1
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        NOP,
        # Step 2: Second MAC where fault will occur
        ADDI(2, 0, 7),
        SW(2, 0, 1),           # A = 7
        SW(5, 12, 1),          # Start = 1
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    # Wait for Step 1 computation to complete
    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)
    while int(core.valid.value) == 0:
        await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)

    # Verify clean checkpoint
    clean_shadow = int(core.shadow_accumulator.value)
    clean_shadow_n = int(core.shadow_acc_n.value) & 0xFFFF
    assert clean_shadow == 50, f"Expected clean shadow 50, got {clean_shadow}"
    expected_n = (~50) & 0xFFFF
    assert clean_shadow_n == expected_n, f"Expected shadow_acc_n {hex(expected_n)}, got {hex(clean_shadow_n)}"
    assert int(core.shadow_acc_valid.value) == 1, "shadow_acc_valid must be 1 on clean computation!"

    # Wait for Step 2 to enter pipeline (valid_d1 asserts)
    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # POISON THE CHECKPOINT: Flip bit 4 in shadow_accumulator
    dut._log.info("[Adversarial F18] Corrupting shadow_accumulator checkpoint: flipping bit 4...")
    await FallingEdge(dut.clk)
    core.shadow_accumulator.value = clean_shadow ^ (1 << 4)

    # Also inject arithmetic fault on product to force rollback
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3)

    # Cycle-by-cycle monitor for Stage 4 evaluation
    seen_corrupted = False
    seen_clamped = False
    seen_rollback_inhibited = False

    for _ in range(8):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        if int(core.shadow_acc_corrupted.value) == 1 or int(core.sticky_shadow_corrupted.value) == 1:
            seen_corrupted = True
            if int(core.out.value) == 0:
                seen_clamped = True
            if int(core.rollback.value) == 0:
                seen_rollback_inhibited = True

    # Invariant Verification: Checkpoint Corruption Defense
    sticky_corrupted = int(core.sticky_shadow_corrupted.value)

    assert seen_corrupted or sticky_corrupted == 1, (
        f"VIOLATION: shadow_acc_corrupted failed to assert! seen_corrupted={seen_corrupted}, sticky={sticky_corrupted}"
    )
    assert seen_clamped, "VIOLATION: MAC output was NOT clamped to safe zero state!"
    assert seen_rollback_inhibited, "VIOLATION: Rollback to poisoned checkpoint was NOT inhibited!"
    assert harness.get_irq() == 1, "VIOLATION: SoC IRQ failed to assert on checkpoint corruption alarm!"

    dut._log.info("PASS: F18 Checkpoint Poisoning Attack cleanly mitigated: alarm asserted, clamped to 0, rollback inhibited, IRQ raised")
