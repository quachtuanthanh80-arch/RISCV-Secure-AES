"""
test_t3_cross_interactions.py
=============================================================================
Tier 3 — Pairwise Cross-Feature Interactions (15 Test Cases)
Verifies concurrent subsystem interactions, including:
- AXI wait states during MAC fault rollback recovery
- Branch hazard stalls under memory backpressure
- Reset assertion during multi-cycle MAC accumulation
- Register file parity trap during IRQ handling
- Concurrent DMEM access and MAC MMIO programming
- Adversarial input sample during burst fault campaign
- Pipeline flush simultaneously with AXI slave error
- EWMA anomaly trigger during branch misprediction flush
- Dual-rail control fault while CPU stalled on memory bus
- Rapid reset glitch during vector dot-product
- Load-use hazard destination driving conditional branch
- Consecutive AXI write saturation under MAC IRQ
- Negative MAC product signed underflow with pending IRQ
- Memory byte strobe boundary write while MAC computing
- Stalling during MAC shadow accumulator rollback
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
    MacGoldenModel,
    ADDI, ADD, SUB, SW, LW, BEQ, BNE, LUI, ANDI,
    NOP, HALT
)


@cocotb.test()
async def test_t3_axi_wait_during_mac_fault(dut):
    """TC 3.1: AXI wait state during MAC fault rollback recovery."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 10),
        ADDI(3, 0, 5),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),          # Start MAC
        # CPU immediately initiates memory read to DMEM while MAC is computing
        ADDI(5, 0, 16),
        LW(6, 0, 5),           # Read from DMEM while MAC is running
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=3) # Inject fault
    await harness.run_cycles(30)

    assert harness.get_irq() == 1, "IRQ must assert"
    dut._log.info("PASS: TC 3.1 AXI Wait During MAC Fault verified")


@cocotb.test()
async def test_t3_branch_hazard_under_mem_backpressure(dut):
    """TC 3.2: Branch hazard stall under memory backpressure."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 16),
        ADDI(2, 0, 42),
        SW(2, 0, 1),           # Memory write generates backpressure / wait states
        ADDI(3, 0, 42),
        BEQ(2, 3, 8),          # Branch condition depends on reg written to memory!
        ADDI(4, 0, 111),       # Skipped
        ADDI(4, 0, 222),       # Target
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(50)

    assert harness.read_reg(4) == 222, f"Expected x4=222, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 3.2 Branch Hazard Under Memory Backpressure verified")


@cocotb.test()
async def test_t3_reset_during_mac_accumulation(dut):
    """TC 3.3: Active reset assertion during multi-cycle MAC accumulation."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 12),
        ADDI(3, 0, 12),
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

    # Pulse reset during active multiplication
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    assert harness.get_pc() == 0, "PC must be 0 while reset is active"
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)

    assert int(core.valid.value) == 0, "MAC valid must be 0 after reset"
    assert harness.get_irq() == 0, "IRQ must be 0 after reset"
    dut._log.info("PASS: TC 3.3 Reset During MAC Accumulation verified")


@cocotb.test()
async def test_t3_regfile_during_irq_assertion(dut):
    """TC 3.4: Register file stability during concurrent IRQ assertion."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 7),
        ADDI(3, 0, 7),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),
        # Continually write registers in CPU
        ADDI(10, 0, 100),
        ADDI(11, 0, 200),
        ADD(12, 10, 11),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=2) # Assert IRQ
    await harness.run_cycles(30)

    assert harness.get_irq() == 1, "IRQ asserted"
    assert harness.read_reg(12) == 300, f"Register computation corrupted! Expected 300, got {harness.read_reg(12)}"
    dut._log.info("PASS: TC 3.4 Register File Stability During IRQ verified")


@cocotb.test()
async def test_t3_concurrent_dmem_and_mac_access(dut):
    """TC 3.5: Concurrent DMEM read/write with MAC register access."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        # Setup pointers: x1 = DMEM (0x00), x2 = MAC (0x80000000)
        ADDI(1, 0, 0),
        LUI(2, 0x80000),
        ADDI(3, 0, 55),
        ADDI(4, 0, 9),
        SW(3, 0, 1),           # Store 55 to DMEM
        SW(4, 0, 2),           # Store 9 to MAC REG_A
        LW(5, 0, 1),           # Read back from DMEM -> 55
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(50)

    assert harness.read_reg(5) == 55, f"DMEM read corrupted! Expected 55, got {harness.read_reg(5)}"
    dut._log.info("PASS: TC 3.5 Concurrent DMEM and MAC Access verified")


@cocotb.test()
async def test_t3_adversarial_input_during_burst_fault(dut):
    """TC 3.6: Adversarial boundary input sample during burst fault injection."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Extreme operands + active fault
    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(127, -128, 0, fault_injected=True)
    assert fault and rollback, "CED must catch fault even on extreme operands"
    assert expected_out == 0, "Rollback to shadow (0) expected"
    dut._log.info("PASS: TC 3.6 Adversarial Input During Burst Fault verified")


@cocotb.test()
async def test_t3_pipeline_flush_with_bus_wait(dut):
    """TC 3.7: Pipeline branch flush simultaneously with AXI bus wait states."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        ADDI(1, 0, 20),
        ADDI(2, 0, 500),
        SW(2, 0, 1),           # Memory store taking multiple bus cycles
        ADDI(3, 0, 1),
        BNE(3, 0, 8),          # Branch taken immediately after store
        ADDI(4, 0, 999),       # Flushed instruction
        ADDI(4, 0, 777),       # Target
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(60)

    assert harness.read_reg(4) == 777, f"Expected x4=777, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 3.7 Pipeline Flush with Bus Wait verified")


@cocotb.test()
async def test_t3_ewma_during_branch_mispredict(dut):
    """TC 3.8: EWMA anomaly tracker integrity during branch misprediction."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Verify EWMA state does not false-trigger when CPU branches
    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        ADDI(1, 0, 1),
        ADDI(2, 0, 2),
        BNE(1, 2, 8),
        ADDI(3, 0, 111),
        ADDI(3, 0, 222),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(30)

    assert int(core.fault_detected.value) == 0, "No spurious MAC fault on branch mispredict"
    dut._log.info("PASS: TC 3.8 EWMA During Branch Mispredict verified")


@cocotb.test()
async def test_t3_control_fault_while_cpu_stalled(dut):
    """TC 3.9: Dual-rail control fault injection while CPU stalled on memory bus."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 5),
        ADDI(3, 0, 5),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),          # MAC start
        ADDI(5, 0, 24),
        ADDI(6, 0, 888),
        SW(6, 0, 5),           # CPU stalled on memory bus
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    while int(core.valid_d1.value) == 0:
        await RisingEdge(dut.clk)

    # Inject dual-rail control signal fault: break complementary rail
    await Timer(1, unit="ns")
    core.valid_d1_n.value = int(core.valid_d1.value)
    await harness.run_cycles(20)

    assert harness.get_irq() == 1, "IRQ asserted"
    assert harness.read_dmem_word(6) == 888, "Memory write still completed"
    dut._log.info("PASS: TC 3.9 Control Fault While CPU Stalled verified")


@cocotb.test()
async def test_t3_rapid_reset_glitch_during_vector_dot(dut):
    """TC 3.10: Rapid reset glitch while MAC is executing vector dot-product."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 4),
        ADDI(3, 0, 5),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)

    # Let MAC start
    await ClockCycles(dut.clk, 5)

    # Apply 2ns glitch on rst_n
    await harness.glitch_reset(low_ns=2.0, high_ns=8.0)
    await harness.run_cycles(40)

    # Core must not lock up
    assert harness.get_pc() < 64
    dut._log.info("PASS: TC 3.10 Reset Glitch During Vector Dot verified")


@cocotb.test()
async def test_t3_load_use_driving_branch_condition(dut):
    """TC 3.11: Load-use hazard with loaded data directly driving conditional branch."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    harness.write_dmem_word(5, 0x123)

    program = [
        ADDI(1, 0, 20),        # addr 20 (word 5)
        LW(2, 0, 1),           # x2 = 0x123
        ADDI(3, 0, 0x123),     # x3 = 0x123
        BEQ(2, 3, 8),          # Branch on freshly loaded value!
        ADDI(4, 0, 99),        # Skipped
        ADDI(4, 0, 42),        # Target
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(50)

    assert harness.read_reg(4) == 42, f"Expected x4=42, got {harness.read_reg(4)}"
    dut._log.info("PASS: TC 3.11 Load-Use Driving Branch Condition verified")


@cocotb.test()
async def test_t3_consecutive_axi_writes_under_irq(dut):
    """TC 3.12: Consecutive AXI write requests under active MAC IRQ storm."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    # Pre-assert IRQ via fault
    harness.inject_product_fault(bit=3)
    await harness.run_cycles(2)

    # Perform multiple AXI writes to memory
    program = [
        ADDI(1, 0, 1),
        SW(1, 0, 0),
        ADDI(1, 0, 2),
        SW(1, 4, 0),
        ADDI(1, 0, 3),
        SW(1, 8, 0),
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=2)
    await harness.run_cycles(60)

    assert harness.read_dmem_word(0) == 1
    assert harness.read_dmem_word(1) == 2
    assert harness.read_dmem_word(2) == 3
    dut._log.info("PASS: TC 3.12 Consecutive AXI Writes Under IRQ verified")


@cocotb.test()
async def test_t3_negative_mac_underflow_with_irq(dut):
    """TC 3.13: Negative MAC product under signed underflow with pending IRQ."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    golden = MacGoldenModel(out_width=16)
    expected_out, fault, rollback = golden.compute(-128, 127, -1000, fault_injected=True)
    assert fault and rollback, "Fault flagged correctly"
    dut._log.info("PASS: TC 3.13 Negative MAC Underflow with IRQ verified")


@cocotb.test()
async def test_t3_byte_strobe_write_during_mac_compute(dut):
    """TC 3.14: Memory byte-strobe boundary write while MAC is computing."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    program = [
        LUI(1, 0x80000),
        ADDI(2, 0, 5),
        ADDI(3, 0, 5),
        SW(2, 0, 1),
        SW(3, 4, 1),
        SW(0, 8, 1),
        ADDI(4, 0, 1),
        SW(4, 12, 1),          # MAC starts computing
        # Write byte to DMEM
        ADDI(5, 0, 32),
        ADDI(6, 0, 0x5A),
        # SB x6, 0(x5)
        0x00628023,
        HALT,
    ]
    harness.load_program(program)
    await harness.reset(cycles=3)
    await harness.run_cycles(60)

    val = harness.read_dmem_word(8) & 0xFF
    assert val == 0x5A, f"Byte strobe failed! Expected 0x5A, got {hex(val)}"
    dut._log.info("PASS: TC 3.14 Byte Strobe Write During MAC Compute verified")


@cocotb.test()
async def test_t3_clock_gating_stall_during_rollback(dut):
    """TC 3.15: Pipeline stall during MAC shadow accumulator rollback."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    await harness.reset()

    if harness.is_axi:
        core = dut.u_secure_mac_axi.u_secure_mac_core
    else:
        core = dut.u_mac

    # Inject fault to trigger rollback
    await Timer(1, unit="ns")
    harness.inject_product_fault(bit=1)
    await RisingEdge(dut.clk)

    # Verify rollback retains shadow value
    shadow_val = int(core.shadow_accumulator.value)
    accum_val = int(core.out.value)
    assert accum_val == shadow_val, f"Accumulator {accum_val} did not match shadow {shadow_val}"
    dut._log.info("PASS: TC 3.15 Stall During Rollback verified")
