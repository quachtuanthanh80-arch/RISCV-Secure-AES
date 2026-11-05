"""
test_t1_ai_inference.py
=============================================================================
Tier 1 — Feature 7: AI Model Integrity & Adversarial Defense
Requirement: ORIGINAL_REQUEST § R2
Scope: Verify AI model FC neuron execution on AXI SoC.
(Note: TC 7.1-7.4 pure-model checks migrated to tb/unit_model/ under TB-04)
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
    ADDI, SW, LW, LUI, ANDI, BEQ,
    NOP, HALT
)


@cocotb.test()
async def test_t1_ai_fc_neuron_dot_product_hardware(dut):
    """
    TC 7.5: Hardware Fully-Connected Neuron Dot-Product on AXI SoC.
    Derivation:
      Neuron inputs: X = [2, -3, 4, 1]
      Neuron weights: W = [5, 6, -2, 10]
      Bias: B = 12
      Y = 2*5 + (-3)*6 + 4*(-2) + 1*10 + 12
        = 10 - 18 - 8 + 10 + 12 = 6.
      Executed through AXI Secure MAC and saved to RAM[12].
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Inputs and weights
    X = [2, -3, 4, 1]
    W = [5, 6, -2, 10]
    expected_acc = 12 + sum(x * w for x, w in zip(X, W))  # 6

    # Program to execute dot-product on Secure MAC over AXI
    program = [
        LUI(1, 0x80000),       # x1 = MAC base
        ADDI(2, 0, 48),        # x2 = RAM target (word 12)
        # Term 1: 2 * 5 + 12 = 22
        ADDI(3, 0, 2),
        ADDI(4, 0, 5),
        ADDI(5, 0, 12),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(5, 8, 1),
        ADDI(6, 0, 1),
        SW(6, 12, 1),
        LW(7, 20, 1),          # poll
        ANDI(8, 7, 2),
        BEQ(8, 0, -8),
        LW(9, 16, 1),          # x9 = 22

        # Term 2: -3 * 6 + 22 = 4
        ADDI(3, 0, -3),
        ADDI(4, 0, 6),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(9, 8, 1),
        SW(6, 12, 1),
        LW(7, 20, 1),
        ANDI(8, 7, 2),
        BEQ(8, 0, -8),
        LW(9, 16, 1),          # x9 = 4

        # Term 3: 4 * -2 + 4 = -4
        ADDI(3, 0, 4),
        ADDI(4, 0, -2),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(9, 8, 1),
        SW(6, 12, 1),
        LW(7, 20, 1),
        ANDI(8, 7, 2),
        BEQ(8, 0, -8),
        LW(9, 16, 1),          # x9 = -4

        # Term 4: 1 * 10 + (-4) = 6
        ADDI(3, 0, 1),
        ADDI(4, 0, 10),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(9, 8, 1),
        SW(6, 12, 1),
        LW(7, 20, 1),
        ANDI(8, 7, 2),
        BEQ(8, 0, -8),
        LW(9, 16, 1),          # x9 = 6

        # Save to RAM[12]
        SW(9, 0, 2),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(400)

    ram_out = harness.read_dmem_word(12)
    dut._log.info(f"Neuron Dot-Product Output in RAM[12]: {ram_out} (Expected: {expected_acc})")
    assert ram_out == expected_acc, f"Neuron execution failed! Expected {expected_acc}, got {ram_out}"
    dut._log.info("PASS: TC 7.5 Hardware FC Neuron Dot-Product verified cleanly")
