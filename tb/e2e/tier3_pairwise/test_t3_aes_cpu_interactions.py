# test_t3_aes_cpu_interactions.py
# CPU, bus and reset activity while aes256_axi is encrypting or reporting a fault (hardened_aes build).

import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[3]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from tb.e2e.harness.soc_e2e_harness import SoCE2EHarness, ADDI, ADD, SW, LW, BEQ, BNE, LUI, NOP, HALT

CTRL, START, IRQ_EN = 0x40, 0x1, 0x8
ZERO_KAT = 0xDC95C078A2408989AD48A21492842087  # NIST CAVP: AES-256, all-zero key and block


async def start(dut, program):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    harness = SoCE2EHarness(dut)
    harness.load_program(program)
    await harness.reset(cycles=4)
    return harness


async def wait_round(dut, rounds=3):
    """Return on a falling edge while the core is in the middle of an encryption."""
    core = dut.u_aes256_axi.u_aes_core
    for _ in range(200):
        await FallingEdge(dut.clk)
        if int(core.busy_q.value) == 1 and int(core.round_cnt_q.value) == rounds:
            return core
    raise AssertionError("AES never reached the requested round")


def dout(dut):
    return sum(int(dut.u_aes256_axi.dout_regs[i].value) << (32 * (3 - i)) for i in range(4))


def fault_program(ctrl):
    """START, then DMEM traffic and register writes that overlap the injected fault."""
    return [
        LUI(1, 0x80000),
        ADDI(4, 0, ctrl),
        SW(4, CTRL, 1),
        ADDI(5, 0, 24),
        ADDI(6, 0, 888),
        SW(6, 0, 5),
        LW(7, 0, 5),
        ADDI(10, 0, 100),
        ADDI(11, 0, 200),
        ADD(12, 10, 11),
        SW(12, 4, 5),
        LW(13, 4, 5),
        HALT,
    ]


async def run_with_fault(dut, ctrl):
    harness = await start(dut, fault_program(ctrl))
    core = await wait_round(dut)
    core.state_reg.value = int(core.state_reg.value) ^ 1
    bus_busy_with_irq = False
    for _ in range(80):
        await FallingEdge(dut.clk)
        bus_busy_with_irq |= harness.get_irq() == 1 and int(dut.u_cpu.mem_valid.value) == 1
    assert harness.aes_state()["fault_alert"] == 1, "RETRY_EN=0: one fault must raise FAULT_ALERT"
    assert dout(dut) == 0, "DOUT must be zeroized"
    assert [harness.read_reg(r) for r in (7, 12, 13)] == [888, 300, 300], "CPU results corrupted by the AES fault"
    assert (harness.read_dmem_word(6), harness.read_dmem_word(7)) == (888, 300)
    return harness, bus_busy_with_irq


@cocotb.test()
async def test_t3_aes_fault_irq_during_bus_traffic(dut):
    """AES raises irq while the CPU (MIE=0) is on the bus: memory traffic and registers stay correct."""
    harness, overlapped = await run_with_fault(dut, START | IRQ_EN)
    assert harness.get_irq() == 1, "irq must follow FAULT_ALERT when IRQ_EN=1"
    assert overlapped, "irq never overlapped a bus access, the scenario was not exercised"


@cocotb.test()
async def test_t3_aes_fault_without_irq_en(dut):
    """IRQ_EN=0: FAULT_ALERT and zeroization still happen, only the irq line stays low."""
    harness, _ = await run_with_fault(dut, START)
    assert harness.get_irq() == 0, "irq must stay low when IRQ_EN=0"


@cocotb.test()
async def test_t3_byte_store_during_encryption(dut):
    """SB and LW to DMEM while the core encrypts: the byte lands and the ciphertext is right."""
    harness = await start(dut, [
        LUI(1, 0x80000), ADDI(4, 0, START), ADDI(5, 0, 32), ADDI(6, 0, 0x5A), SW(0, 0, 5),
        SW(4, CTRL, 1),
        0x00628023,            # sb x6, 0(x5)
        LW(7, 0, 5), HALT,
    ])
    await wait_round(dut, 1)
    await harness.run_cycles(60)
    assert harness.read_reg(7) == 0x5A
    assert dout(dut) == ZERO_KAT and harness.aes_state()["done"] == 1


@cocotb.test()
async def test_t3_branch_after_store_wait(dut):
    """A taken branch right after a multi-cycle store redirects correctly (equal and not-equal forms)."""
    harness = await start(dut, [
        ADDI(1, 0, 16), ADDI(2, 0, 42), SW(2, 0, 1), ADDI(3, 0, 42),
        BEQ(2, 3, 8), ADDI(4, 0, 111), ADDI(5, 0, 222),
        SW(2, 4, 1), BNE(3, 0, 8), ADDI(4, 0, 112), ADDI(6, 0, 333), HALT,
    ])
    await harness.run_cycles(80)
    assert [harness.read_reg(r) for r in (4, 5, 6)] == [0, 222, 333]
