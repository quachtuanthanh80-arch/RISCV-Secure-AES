import cocotb
from cocotb.triggers import Timer

@cocotb.test()
async def test_intentional_fail(dut):
    """Intentional failure test case to verify runner gate detects failure."""
    await Timer(1, unit="ns")
    assert False, "Intentional gate probe failure (verifying TB-01 gate catches this)"
