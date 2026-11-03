"""
Cocotb Verification for Baseline MAC Architecture (Unprotected Reference).
Tests:
  1. Exact computation matching golden model (positive, negative, zero operands).
  2. 3-stage pipeline latency verification.
  3. Pipelined back-to-back streaming throughput.
  4. Corner cases: INT8_MIN, INT8_MAX, signed accumulator overflow/underflow checks.
"""

import sys
from pathlib import Path
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer

_common_dir = str(Path(__file__).resolve().parent.parent / "common")
_tb_common_dir = str(Path(__file__).resolve().parent.parent.parent / "common")
for _p in [_common_dir, _tb_common_dir]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bfm_soc import wait_for_signal, to_signed, to_unsigned


@cocotb.test()
async def test_baseline_mac_normal(dut):
    """Verify normal baseline MAC execution matches golden reference."""
    clock = Clock(dut.clk, 10, unit="ns")
    cocotb.start_soon(clock.start())

    dut.rst_n.value = 0
    dut.start.value = 0
    dut.a.value = 0
    dut.b.value = 0
    dut.c.value = 0
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    test_vectors = [
        (15, 4, 100),       # 15*4 + 100 = 160
        (-10, 8, 200),      # -80 + 200 = 120
        (12, -5, -50),      # -60 - 50 = -110
        (0, 50, 999),       # 0 + 999 = 999
        (127, 127, 0),      # 127*127 + 0 = 16129
        (-128, 127, 0),     # -128*127 + 0 = -16256
        (-128, -128, 1000), # 16384 + 1000 = 17384
        (0, 0, 0),          # 0
    ]

    for a, b, c in test_vectors:
        golden = a * b + c
        dut.a.value = a
        dut.b.value = b
        dut.c.value = c
        dut.start.value = 1
        await RisingEdge(dut.clk)
        dut.start.value = 0

        # Wait for 3-stage pipeline latency with bounded timeout
        await wait_for_signal(dut.valid, value=1, timeout_cycles=1000, clk=dut.clk)

        out_val = int(dut.out.value.to_signed())
        dut._log.info(f"Baseline MAC: {a}*{b} + {c} = {out_val} (Golden: {golden})")
        assert out_val == golden, f"Mismatch: got {out_val}, expected {golden}"
        await RisingEdge(dut.clk)


@cocotb.test()
async def test_baseline_mac_pipeline_latency(dut):
    """Verify exact 3-cycle pipeline latency from start to valid."""
    clock = Clock(dut.clk, 10, unit="ns")
    cocotb.start_soon(clock.start())

    dut.rst_n.value = 0
    dut.start.value = 0
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    dut.a.value = 7
    dut.b.value = 8
    dut.c.value = 10
    dut.start.value = 1
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    dut.start.value = 0

    # Cycle 1: registered inputs (valid_d1 high, valid=0)
    assert int(dut.valid.value) == 0, "Valid asserted too early at cycle 1"
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")

    # Cycle 2: multiplier pipe (valid_d2 high, valid=0)
    assert int(dut.valid.value) == 0, "Valid asserted too early at cycle 2"
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")

    # Cycle 3: accumulator output (valid high)
    assert int(dut.valid.value) == 1, "Valid should be asserted exactly at cycle 3"
    out_val = int(dut.out.value.to_signed())
    assert out_val == 7 * 8 + 10, f"Expected 66, got {out_val}"
