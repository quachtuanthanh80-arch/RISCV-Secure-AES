# File: tb/cocotb/top_module_axi/test_top_module_axi.py
# Chức năng: Test tích hợp SoC top_module_axi: CPU RV32I điều khiển dmem_axi và aes256_axi qua AXI4-Lite bằng micro-program.

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

AES_BASE = 0x8000_0000
OFF_KEY, OFF_DIN, OFF_DOUT = 0x00, 0x20, 0x30
OFF_CTRL, OFF_STATUS = 0x40, 0x44
CTRL_START, CTRL_SW_ZEROIZE = 0x1, 0x4
ST_DONE, ST_FAULT_ALERT, ST_ZEROIZED = 1 << 1, 1 << 3, 1 << 6

# NIST FIPS-197 Appendix C.3 (AES-256); ciphertext is recomputed below with an independent library.
C3_KEY = bytes(range(32))
C3_PT = bytes.fromhex("00112233445566778899aabbccddeeff")


# RV32I encoders (subset used by the micro-programs)
def _i(imm, rs1, f3, rd, op):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def _s(imm, rs2, rs1, f3=0x2):
    imm &= 0xFFF
    return ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | 0x23


def _b(off, rs2, rs1, f3):
    off &= 0x1FFF
    return (((off >> 12) & 1) << 31) | (((off >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) | \
           (f3 << 12) | (((off >> 1) & 0xF) << 8) | (((off >> 11) & 1) << 7) | 0x63


def lui(rd, imm20):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | 0x37


def addi(rd, rs1, imm):
    return _i(imm, rs1, 0x0, rd, 0x13)


def andi(rd, rs1, imm):
    return _i(imm, rs1, 0x7, rd, 0x13)


def lw(rd, off, rs1):
    return _i(off, rs1, 0x2, rd, 0x03)


def sw(rs2, off, rs1):
    return _s(off, rs2, rs1)


def beq(rs1, rs2, off):
    return _b(off, rs2, rs1, 0x0)


HALT = 0x0000006F  # jal x0, 0


def li(rd, value):
    """lui + addi pair loading a 32-bit constant (addi immediate is sign-extended)."""
    value &= 0xFFFFFFFF
    upper = ((value + 0x800) >> 12) & 0xFFFFF
    lower = (value - (upper << 12)) & 0xFFF
    return [lui(rd, upper), addi(rd, rd, lower if lower < 0x800 else lower - 0x1000)]


def be_words(data: bytes):
    return [int.from_bytes(data[i:i + 4], "big") for i in range(0, len(data), 4)]


def golden_encrypt(key: bytes, pt: bytes) -> bytes:
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(pt) + enc.finalize()


def prog_load_and_start(key: bytes, pt: bytes):
    """x1 = AES base; write KEY0..7 and DIN0..3 big-endian, set START, poll STATUS.DONE."""
    p = [lui(1, AES_BASE >> 12)]
    for i, w in enumerate(be_words(key)):
        p += li(2, w) + [sw(2, OFF_KEY + 4 * i, 1)]
    for i, w in enumerate(be_words(pt)):
        p += li(2, w) + [sw(2, OFF_DIN + 4 * i, 1)]
    p += [addi(2, 0, CTRL_START), sw(2, OFF_CTRL, 1)]
    p += [lw(3, OFF_STATUS, 1), andi(3, 3, ST_DONE), beq(3, 0, -8)]
    return p


async def start_soc(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.test_mode.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)


DONE_MARKER = 0x600DF00D
MARKER_WORD = 1023  # last word of the 4 KB dmem (byte address 0xFFC)


def prog_finish():
    """Store DONE_MARKER at dmem 0xFFC, then park on jal x0,0."""
    return li(5, DONE_MARKER) + [lui(6, 0x1), sw(5, -4, 6), HALT]


async def run_program(dut, program, max_cycles=4000):
    """Load IMEM, release reset, run until the program stores DONE_MARKER (bounded by max_cycles)."""
    program = program + prog_finish()
    for i in range(len(program) + 8):
        dut.u_cpu.u_imem.RAM[i].value = program[i] if i < len(program) else 0x00000013
    dut.u_dmem_axi.u_ram.RAM[MARKER_WORD].value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    for cyc in range(max_cycles):
        await RisingEdge(dut.clk)
        if int(dut.u_dmem_axi.u_ram.RAM[MARKER_WORD].value) == DONE_MARKER:
            await ClockCycles(dut.clk, 4)
            return cyc
    raise AssertionError(f"program did not store DONE_MARKER within {max_cycles} cycles")


def reg(dut, idx):
    return int(dut.u_cpu.u_regfile.registers[idx].value)


@cocotb.test()
async def test_axi_soc_reset(dut):
    """Reset state: irq low, PC at 0, AES core idle and not alerted."""
    await start_soc(dut)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 3)
    assert int(dut.irq.value) == 0, "irq must be 0 after reset"
    assert int(dut.u_cpu.PC_IF.value) in (0, 4, 8, 12), "CPU must fetch from the reset vector 0"
    assert int(dut.u_aes256_axi.core_fault_alert.value) == 0, "FAULT_ALERT must be 0 after reset"


@cocotb.test()
async def test_axi_soc_dmem_read_write(dut):
    """CPU SW/LW to dmem_axi through the crossbar (slave 0)."""
    await start_soc(dut)
    program = [addi(1, 0, 16), addi(2, 0, 1234), sw(2, 0, 1), lw(3, 0, 1)]
    await run_program(dut, program)
    assert int(dut.u_dmem_axi.u_ram.RAM[4].value) == 1234, "dmem word 4 must hold 1234"
    assert reg(dut, 3) == 1234, "x3 must read back 1234"


@cocotb.test()
async def test_axi_soc_aes_fips197_c3(dut):
    """CPU loads FIPS-197 C.3 into aes256_axi, polls DONE, reads DOUT; KEY/DIN read back as 0."""
    await start_soc(dut)
    program = prog_load_and_start(C3_KEY, C3_PT)
    program += [lw(10 + i, OFF_DOUT + 4 * i, 1) for i in range(4)]
    program += [lw(14, OFF_KEY, 1), lw(15, OFF_DIN + 12, 1)]
    cycles = await run_program(dut, program)

    expected = be_words(golden_encrypt(C3_KEY, C3_PT))
    got = [reg(dut, 10 + i) for i in range(4)]
    dut._log.info(f"DOUT={[hex(w) for w in got]} expected={[hex(w) for w in expected]} cycles={cycles}")
    assert got == expected, "ciphertext read by the CPU must match the independent golden model"
    assert reg(dut, 14) == 0 and reg(dut, 15) == 0, "KEY0 and DIN3 are write-only and must read as 0"


@cocotb.test()
async def test_axi_soc_aes_sw_zeroize(dut):
    """After a completed block, CTRL.SW_ZEROIZE clears the secrets: DOUT reads 0, ZEROIZED=1, FAULT_ALERT=0."""
    await start_soc(dut)
    program = prog_load_and_start(C3_KEY, C3_PT)
    program += [addi(2, 0, CTRL_SW_ZEROIZE), sw(2, OFF_CTRL, 1)]
    program += [lw(16, OFF_STATUS, 1), lw(17, OFF_DOUT, 1)]
    await run_program(dut, program)

    status = reg(dut, 16)
    assert status & ST_ZEROIZED, f"STATUS.ZEROIZED must be 1 after SW_ZEROIZE (STATUS=0x{status:08x})"
    assert not status & ST_FAULT_ALERT, f"SW_ZEROIZE must not raise FAULT_ALERT (STATUS=0x{status:08x})"
    assert reg(dut, 17) == 0, "DOUT0 must read 0 after zeroization"
    for i in range(8):
        assert int(dut.u_aes256_axi.key_regs[i].value) == 0, f"key_regs[{i}] must be cleared"
    assert int(dut.irq.value) == 0, "irq must stay 0 for a software zeroize"
