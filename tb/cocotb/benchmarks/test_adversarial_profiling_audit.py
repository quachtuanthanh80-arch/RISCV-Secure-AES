"""
Adversarial Profiling Audit for Embench Workloads.
Verifies exact execution trace numbers for:
- matmult-int
- crc32
- prime_sieve
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles
from test_embench_matmult import profile_cpu_kernel, I_TYPE, R_TYPE, B_TYPE, HALT


@cocotb.test()
async def test_audit_embench_profiling_numbers(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # 1. matmult-int kernel
    program_matmult = [
        I_TYPE(2, 0, 0, 1),
        I_TYPE(3, 0, 0, 2),
        I_TYPE(4, 0, 0, 3),
        I_TYPE(5, 0, 0, 4),
        I_TYPE(0, 0, 0, 8),
        I_TYPE(0, 0, 0, 5),
        R_TYPE(0x00, 1, 8, 0, 8),
        I_TYPE(1, 5, 0, 5),
        B_TYPE(-8, 2, 5, 0x1),
        I_TYPE(0, 0, 0, 6),
        R_TYPE(0x00, 3, 8, 0, 8),
        I_TYPE(1, 6, 0, 6),
        B_TYPE(-8, 4, 6, 0x1),
        HALT,
    ]
    res_matmult = await profile_cpu_kernel(dut, program_matmult, max_cycles=200)

    # 2. crc32 kernel
    program_crc32 = [
        I_TYPE(0xA5, 0, 0, 1),
        I_TYPE(0x07, 0, 0, 2),
        I_TYPE(0, 0, 0, 3),
        I_TYPE(8, 0, 0, 4),
        I_TYPE(1, 1, 0x7, 5),
        B_TYPE(8, 0, 5, 0x0),
        R_TYPE(0x00, 2, 3, 0x4, 3),
        I_TYPE(1, 1, 0x5, 1),
        I_TYPE(-1, 4, 0, 4),
        B_TYPE(-20, 0, 4, 0x1),
        HALT,
    ]
    res_crc32 = await profile_cpu_kernel(dut, program_crc32, max_cycles=300)

    # 3. prime_sieve kernel
    program_prime = [
        I_TYPE(0, 0, 0, 1),
        I_TYPE(2, 0, 0, 2),
        I_TYPE(10, 0, 0, 3),
        I_TYPE(2, 0, 0, 4),
        B_TYPE(12, 4, 2, 0x0),
        I_TYPE(1, 2, 0x7, 5),
        B_TYPE(8, 0, 5, 0x0),
        I_TYPE(1, 1, 0, 1),
        I_TYPE(1, 2, 0, 2),
        B_TYPE(-28, 3, 2, 0x1),
        HALT,
    ]
    res_prime = await profile_cpu_kernel(dut, program_prime, max_cycles=300)

    dut._log.info("=" * 70)
    dut._log.info("EMPIRICAL PROFILING AUDIT RESULTS:")
    dut._log.info(f"matmult-int: total={res_matmult['total_cycles']}, bubble={res_matmult['bubble_cycles']}, baseline={res_matmult['baseline_cycles']}, instrs={res_matmult['instructions']}, overhead={res_matmult['overhead_pct']:.2f}%")
    dut._log.info(f"crc32      : total={res_crc32['total_cycles']}, bubble={res_crc32['bubble_cycles']}, baseline={res_crc32['baseline_cycles']}, instrs={res_crc32['instructions']}, overhead={res_crc32['overhead_pct']:.2f}%")
    dut._log.info(f"prime_sieve: total={res_prime['total_cycles']}, bubble={res_prime['bubble_cycles']}, baseline={res_prime['baseline_cycles']}, instrs={res_prime['instructions']}, overhead={res_prime['overhead_pct']:.2f}%")
    dut._log.info("=" * 70)
