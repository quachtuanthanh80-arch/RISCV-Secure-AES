# test_t5_reset_glitch.py
# rst_n pulses around the clock edge: unsampled pulses are ignored, sampled ones give one complete reset.

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[3]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer
from tb.e2e.harness.soc_e2e_harness import SoCE2EHarness, ADDI, JAL, NOP

COUNTER = [ADDI(1, 1, 1), NOP, NOP, JAL(0, -12)]


async def start_counter(dut):
    harness = SoCE2EHarness(dut)
    harness.load_program(COUNTER)
    await harness.reset(cycles=4)
    await harness.run_cycles(40)
    assert harness.read_reg(1) > 1, "counter loop is not running"
    return harness


async def pulse_and_watch(dut, width_ns, cycles=12):
    """Pull rst_n low 2 ns after a falling edge (3 ns before the rising edge); return cycles spent in reset."""
    await FallingEdge(dut.clk)
    await Timer(2, unit="ns")
    dut.rst_n.value = 0
    await Timer(int(width_ns * 1000), unit="ps")
    dut.rst_n.value = 1
    low = 0
    for _ in range(cycles):
        await FallingEdge(dut.clk)
        low += int(dut.u_rst_glitch_filter.rst_filtered.value) == 0
    return low


@cocotb.test()
async def test_t5_unsampled_glitch_is_ignored(dut):
    """Pulses that end before the rising edge never reach the reset tree and the program keeps its state."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = await start_counter(dut)
    for width in (0.5, 1.0, 2.0, 2.5):
        before = harness.read_reg(1)
        assert await pulse_and_watch(dut, width) == 0, f"{width} ns pulse reset the SoC"
        assert harness.read_reg(1) > before, f"{width} ns pulse disturbed the running program"


@cocotb.test()
async def test_t5_sampled_glitch_gives_a_complete_reset(dut):
    """A pulse seen by one rising edge is not filtered: it must produce a full reset, never a partial one."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    for width in (3.5, 5.0, 7.5, 8.5):
        harness = await start_counter(dut)
        count = harness.read_reg(1)
        low = await pulse_and_watch(dut, width)
        assert low >= 3, f"{width} ns pulse: reset held only {low} cycles"
        assert harness.read_reg(1) < count, f"{width} ns pulse: registers survived the reset"
        await harness.run_cycles(20)
        assert harness.read_reg(1) > 1, "program did not restart"


@cocotb.test()
async def test_t5_valid_reset_release_latency(dut):
    """A five-cycle reset clears the PC and is released only after the filter has seen a stable high level."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = await start_counter(dut)
    flt = dut.u_rst_glitch_filter
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    assert int(flt.rst_filtered.value) == 0 and harness.get_pc() == 0
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)
    await FallingEdge(dut.clk)
    assert int(flt.rst_filtered.value) == 0, "reset released too early"
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    assert int(flt.rst_filtered.value) == 1, "reset never released"
    await harness.run_cycles(30)
    assert harness.read_reg(1) > 1
