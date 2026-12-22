# test_t5_reset_during_bus.py
# Reset asserted while each AXI channel has VALID high; built with SYNTHESIS because the bridge checker races with the async reset edge.

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[3]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge
from tb.e2e.harness.soc_e2e_harness import SoCE2EHarness, ADDI, SW, LW, LUI, JAL


async def reset_after(dut, harness, delay):
    """Pull rst_n low after `delay` cycles; return the channels whose VALID was high in the last cycle before the SoC reset."""
    channels = ("aw", "w", "b", "ar", "r")
    await ClockCycles(dut.clk, delay)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    active = set()
    for _ in range(10):
        busy = {c for c in channels if int(getattr(dut, f"m_axi_{c}valid").value)}
        if int(dut.rst_n_filtered.value) == 0:
            assert not busy, f"VALID still high in reset: {busy}"
            break
        active = busy
        await FallingEdge(dut.clk)
    else:
        raise AssertionError("reset never reached the SoC")
    for _ in range(3):
        await FallingEdge(dut.clk)
        assert not any(int(getattr(dut, f"m_axi_{c}valid").value) for c in channels), "VALID rose in reset"
    dut.rst_n.value = 1
    return active


@cocotb.test()
async def test_t5_reset_during_axi_handshake(dut):
    """A store/load loop keeps the bus busy while the reset point sweeps over more than one loop period.
    Every VALID must drop in reset, every channel must have been hit, and the loop must restart from zero."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    for name, base, load in (("dmem", 0x00000, 0x20), ("aes", 0x80000, 0x44)):
        harness.load_program([LUI(1, base), ADDI(2, 2, 1), SW(2, 0x20, 1), LW(3, load, 1), JAL(0, -12)])
        await harness.reset(cycles=4)
        hit = set()
        for delay in range(40, 70):
            hit |= await reset_after(dut, harness, delay)
            await harness.run_cycles(12)
            restarted = harness.read_reg(2)
            await harness.run_cycles(60)
            count = harness.read_reg(2)
            assert restarted <= 1 < count, f"{name}, delay {delay}: loop went {restarted} -> {count} after reset"
            if name == "dmem":
                assert count - harness.read_reg(3) in (0, 1), f"delay {delay}: loaded {harness.read_reg(3)}, stored {count}"
        assert hit == {"aw", "w", "b", "ar", "r"}, f"{name}: reset only hit channels {sorted(hit)}"
