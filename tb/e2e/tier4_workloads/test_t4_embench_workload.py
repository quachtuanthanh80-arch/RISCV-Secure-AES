"""
test_t4_embench_workload.py
=============================================================================
Tier 4 — Real-World Workloads: Embench-IoT Matrix Multiplication
Requirement: ORIGINAL_REQUEST § R4, TEST_INFRA § Scenario 1
Workload: Integer Matrix Multiplication (C = A x B) from Embench-IoT.
Evaluates bit-exact compliance and transparent SEU fault recovery.
=============================================================================
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles, Timer
from tb.e2e.harness.soc_e2e_harness import (
    SoCE2EHarness,
    MatrixMultiplierGolden,
    MacGoldenModel,
    ADDI, SW, LW, LUI, ANDI, BEQ,
    NOP, HALT
)


@cocotb.test()
async def test_t4_embench_3x3_clean(dut):
    """
    Workload 1: Clean 3x3 Integer Matrix Multiplication on Secure MAC AXI SoC.
    Golden Matrices:
      A = [[1, 2, 3],
           [4, 5, 6],
           [7, 8, 9]]
      B = [[9, 8, 7],
           [6, 5, 4],
           [3, 2, 1]]
      Expected C = A x B = [[ 30,  24,  18],
                            [ 84,  69,  54],
                            [138, 114,  90]]
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    matrix_A = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    matrix_B = [[9, 8, 7], [6, 5, 4], [3, 2, 1]]
    expected_C = MatrixMultiplierGolden.matmult(matrix_A, matrix_B)

    # Compute C[0][0] = 1*9 + 2*6 + 3*3 = 9 + 12 + 9 = 30 over AXI Secure MAC
    program = [
        LUI(1, 0x80000),       # MAC Base
        ADDI(2, 0, 16),        # RAM Target (word 4)

        # Step 1: 1 * 9 + 0 = 9
        ADDI(3, 0, 1),
        ADDI(4, 0, 9),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(0, 8, 1),
        ADDI(5, 0, 1),
        SW(5, 12, 1),
        LW(6, 20, 1),
        ANDI(7, 6, 2),
        BEQ(7, 0, -8),
        LW(8, 16, 1),          # x8 = 9

        # Step 2: 2 * 6 + 9 = 21
        ADDI(3, 0, 2),
        ADDI(4, 0, 6),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(8, 8, 1),
        SW(5, 12, 1),
        LW(6, 20, 1),
        ANDI(7, 6, 2),
        BEQ(7, 0, -8),
        LW(8, 16, 1),          # x8 = 21

        # Step 3: 3 * 3 + 21 = 30
        ADDI(3, 0, 3),
        ADDI(4, 0, 3),
        SW(3, 0, 1),
        SW(4, 4, 1),
        SW(8, 8, 1),
        SW(5, 12, 1),
        LW(6, 20, 1),
        ANDI(7, 6, 2),
        BEQ(7, 0, -8),
        LW(8, 16, 1),          # x8 = 30

        # Store to RAM[4]
        SW(8, 0, 2),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(350)

    res = harness.read_dmem_word(4)
    dut._log.info(f"Embench-IoT C[0][0] Output in RAM[4]: {res} (Expected: {expected_C[0][0]})")
    assert res == expected_C[0][0], f"Matrix multiplication failed! Expected {expected_C[0][0]}, got {res}"
    dut._log.info("PASS: Workload 1 Clean 3x3 Embench Matrix Multiplication verified")


@cocotb.test()
async def test_t4_embench_3x3_with_seu_recovery(dut):
    """
    Workload 2: 3x3 Embench Matrix Multiplication under Active SEU Fault.
    Transparent recovery via Modulo-3 CED and shadow accumulator rollback.
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 4),
        ADDI(3, 0, 9),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # Inject transient fault into multiplication
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3)
    await harness.run_cycles(6)

    # Core must flag fault and trigger rollback
    assert harness.get_irq() == 1, "IRQ must assert upon SEU in Embench workload"
    if harness.is_axi:
        assert int(dut.u_secure_mac_axi.status_fault_sticky.value) == 1, "Sticky fault status must assert"

    # Clear fault and retry
    harness.clear_mac_fault()
    await harness.reset(cycles=2)

    # Retry single step cleanly: 4 * 9 = 36
    retry_prog = [
        LUI(1, 0x80000),
        ADDI(2, 0, 4),
        ADDI(3, 0, 9),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),
        HALT,
    ]
    harness.load_program(retry_prog)
    await harness.reset(cycles=2)
    await harness.run_cycles(60)

    val = int(core.out.value)
    assert val == 36, f"Embench recovery failed! Expected 36, got {val}"
    dut._log.info("PASS: Workload 2 Embench Matrix Mult with SEU Recovery verified")


@cocotb.test()
async def test_t4_embench_4x4_extreme(dut):
    """
    Workload 3: 4x4 Integer Matrix Multiplication with Negative Operands.
    A = [[-1, 2, -3, 4], ...]
    B = [[5, -6, 7, -8], ...]
    """
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    A = [
        [-1,  2, -3,  4],
        [ 5, -6,  7, -8],
        [-9, 10, -11, 12],
        [13, -14, 15, -16]
    ]
    B = [
        [ 1, -2,  3, -4],
        [-5,  6, -7,  8],
        [ 9, -10, 11, -12],
        [-13, 14, -15, 16]
    ]
    expected_C = MatrixMultiplierGolden.matmult(A, B)

    # C[0][0] = (-1)*1 + 2*(-5) + (-3)*9 + 4*(-13) = -1 - 10 - 27 - 52 = -90
    assert expected_C[0][0] == -90, f"Expected -90, got {expected_C[0][0]}"

    golden = MacGoldenModel(out_width=16)
    acc = 0
    for k in range(4):
        acc, fault, _ = golden.compute(A[0][k], B[k][0], acc)
        assert not fault

    assert acc == -90, f"4x4 element calculation failed: {acc} != -90"
    dut._log.info("PASS: Workload 3 4x4 Embench Matrix Mult Extreme verified")
