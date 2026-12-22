"""
Cocotb suite for cpu_to_axi_master (registered CPU-to-AXI4-Lite master bridge).
The CPU side holds mem_valid/mem_addr/mem_write/mem_wdata stable until the edge that samples mem_ready
(cpu_to_axi_master_sva stability rule); the AXI side is a reactive slave model with configurable READY stalls
and B/R latency. Each cycle samples pre-edge values at the falling edge and drives 1 ns after the rising edge.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

TIMEOUT_CYCLES = 60


async def sample_cycle(dut):
    await FallingEdge(dut.clk)
    await ReadOnly()


async def next_cycle(dut):
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")


class AxiSlave:
    """AXI4-Lite slave memory on the bridge's m_axi port."""

    def __init__(self, dut, aw_stall=0, w_stall=0, ar_stall=0, resp_lat=0):
        self.dut = dut
        self.aw_stall, self.w_stall, self.ar_stall, self.resp_lat = aw_stall, w_stall, ar_stall, resp_lat
        self.mem = {}
        self.writes = []
        self.reads = []
        self.max_outstanding = 0

    def reset_outputs(self):
        d = self.dut
        for s in (d.m_axi_awready, d.m_axi_wready, d.m_axi_bvalid, d.m_axi_arready, d.m_axi_rvalid):
            s.value = 0
        d.m_axi_bresp.value = 0
        d.m_axi_rresp.value = 0
        d.m_axi_rdata.value = 0

    async def run(self):
        d = self.dut
        aw = w = ar = None
        aw_wait = w_wait = ar_wait = 0
        b_delay = r_delay = None
        while True:
            await sample_cycle(d)
            awv, wv, arv = int(d.m_axi_awvalid.value), int(d.m_axi_wvalid.value), int(d.m_axi_arvalid.value)
            aw_fire = awv and int(d.m_axi_awready.value)
            w_fire = wv and int(d.m_axi_wready.value)
            ar_fire = arv and int(d.m_axi_arready.value)
            b_fire = int(d.m_axi_bvalid.value) and int(d.m_axi_bready.value)
            r_fire = int(d.m_axi_rvalid.value) and int(d.m_axi_rready.value)
            awaddr, wdata, wstrb = int(d.m_axi_awaddr.value), int(d.m_axi_wdata.value), int(d.m_axi_wstrb.value)
            araddr = int(d.m_axi_araddr.value)
            self.max_outstanding = max(self.max_outstanding, (awv or wv) + arv)
            await next_cycle(d)

            if aw_fire:
                aw = awaddr
            if w_fire:
                w = (wdata, wstrb)
            if ar_fire:
                ar = araddr
            if b_fire:
                d.m_axi_bvalid.value = 0
            if r_fire:
                d.m_axi_rvalid.value = 0

            aw_wait = aw_wait + 1 if (awv and aw is None and not aw_fire) else 0
            w_wait = w_wait + 1 if (wv and w is None and not w_fire) else 0
            ar_wait = ar_wait + 1 if (arv and ar is None and not ar_fire) else 0
            d.m_axi_awready.value = int(awv and aw is None and not aw_fire and aw_wait >= self.aw_stall)
            d.m_axi_wready.value = int(wv and w is None and not w_fire and w_wait >= self.w_stall)
            d.m_axi_arready.value = int(arv and ar is None and not ar_fire and ar_wait >= self.ar_stall)

            if aw is not None and w is not None and not int(d.m_axi_bvalid.value):
                b_delay = self.resp_lat if b_delay is None else b_delay - 1
                if b_delay <= 0:
                    self.writes.append((aw, w[0], w[1]))
                    mask = sum(0xFF << (8 * i) for i in range(4) if (w[1] >> i) & 1)
                    self.mem[aw] = (self.mem.get(aw, aw ^ 0x5A5A_0000) & ~mask) | (w[0] & mask)
                    d.m_axi_bresp.value = 0
                    d.m_axi_bvalid.value = 1
                    aw = w = None
                    b_delay = None
            if ar is not None and not int(d.m_axi_rvalid.value):
                r_delay = self.resp_lat if r_delay is None else r_delay - 1
                if r_delay <= 0:
                    self.reads.append(ar)
                    d.m_axi_rdata.value = self.mem.get(ar, ar ^ 0x5A5A_0000)
                    d.m_axi_rresp.value = 0
                    d.m_axi_rvalid.value = 1
                    ar = None
                    r_delay = None


async def cpu_access(dut, addr, write, wdata=0, wstrb=0xF):
    """One CPU request; returns (mem_rdata, cycles until mem_ready)."""
    dut.mem_addr.value = addr
    dut.mem_write.value = int(write)
    dut.mem_wdata.value = wdata
    dut.mem_wstrb.value = wstrb if write else 0
    dut.mem_valid.value = 1
    for cycle in range(1, TIMEOUT_CYCLES + 1):
        await sample_cycle(dut)
        ready = int(dut.mem_ready.value)
        rdata = int(dut.mem_rdata.value)
        await next_cycle(dut)
        if ready:
            dut.mem_valid.value = 0
            return rdata, cycle
    raise AssertionError(f"{'write' if write else 'read'} 0x{addr:08x}: mem_ready not seen in {TIMEOUT_CYCLES} cycles")


async def setup(dut, **slave_cfg):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    slave = AxiSlave(dut, **slave_cfg)
    slave.reset_outputs()
    dut.mem_valid.value = 0
    dut.mem_write.value = 0
    dut.mem_addr.value = 0
    dut.mem_wdata.value = 0
    dut.mem_wstrb.value = 0
    dut.rst_n.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    dut.rst_n.value = 1
    await next_cycle(dut)
    cocotb.start_soon(slave.run())
    return slave


@cocotb.test()
async def test_idle_state(dut):
    """After reset no AXI channel is valid, mem_ready is low and the fixed AXI fields are correct."""
    await setup(dut)
    await sample_cycle(dut)
    for name in ("m_axi_awvalid", "m_axi_wvalid", "m_axi_arvalid", "m_axi_bready", "m_axi_rready", "mem_ready"):
        assert int(getattr(dut, name).value) == 0, f"{name} high in idle"
    assert int(dut.m_axi_awprot.value) == 0b001 and int(dut.m_axi_arprot.value) == 0b001


@cocotb.test()
async def test_write_strobes(dut):
    """WSTRB carries the CPU byte enables for every SB/SH/SW lane, also while W is stalled."""
    slave = await setup(dut, aw_stall=0, w_stall=2)
    strobes = [0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100, 0b1111]
    for i, strb in enumerate(strobes):
        await cpu_access(dut, 4 * i, True, 0x1122_3344, wstrb=strb)
    assert slave.writes == [(4 * i, 0x1122_3344, strb) for i, strb in enumerate(strobes)]


@cocotb.test()
async def test_single_write(dut):
    """A write reaches the slave with the CPU's address and data and completes once B is accepted."""
    slave = await setup(dut)
    _, cycles = await cpu_access(dut, 0x0000_0100, True, 0xDEADBEEF)
    assert slave.writes == [(0x0000_0100, 0xDEADBEEF, 0xF)]
    dut._log.info(f"write latency {cycles} cycles")


@cocotb.test()
async def test_single_read(dut):
    """A read returns the slave's R data on mem_rdata in the mem_ready cycle."""
    slave = await setup(dut)
    slave.mem[0x8000_0044] = 0x1234_5678
    rdata, cycles = await cpu_access(dut, 0x8000_0044, False)
    assert rdata == 0x1234_5678 and slave.reads == [0x8000_0044]
    dut._log.info(f"read latency {cycles} cycles")


@cocotb.test()
async def test_slow_slave_write_backpressure(dut):
    """AW and W accepted on different cycles plus a delayed B still produce exactly one write."""
    slave = await setup(dut, aw_stall=3, w_stall=1, resp_lat=2)
    _, cycles = await cpu_access(dut, 0x0000_0200, True, 0xA5A5_5A5A)
    assert slave.writes == [(0x0000_0200, 0xA5A5_5A5A, 0xF)]
    assert cycles > 4, f"mem_ready after {cycles} cycles despite stalled slave"


@cocotb.test()
async def test_slow_slave_read_backpressure(dut):
    """A stalled ARREADY and delayed R still return the right data with a single AR handshake."""
    slave = await setup(dut, ar_stall=4, resp_lat=3)
    slave.mem[0x0000_0300] = 0x0BAD_F00D
    rdata, cycles = await cpu_access(dut, 0x0000_0300, False)
    assert rdata == 0x0BAD_F00D and slave.reads == [0x0000_0300]
    assert cycles > 5, f"mem_ready after {cycles} cycles despite stalled slave"


@cocotb.test()
async def test_burst_random_transactions(dut):
    """Random reads and writes against a stalling slave match a reference memory, one channel at a time."""
    slave = await setup(dut, aw_stall=1, w_stall=2, ar_stall=1, resp_lat=1)
    rng = random.Random(0xB41D)
    ref = {}
    for _ in range(60):
        addr = rng.randrange(0, 64) * 4
        if rng.random() < 0.5:
            data = rng.getrandbits(32)
            strb = rng.choice([0b0001, 0b0010, 0b0100, 0b1000, 0b0011, 0b1100, 0b1111])
            await cpu_access(dut, addr, True, data, wstrb=strb)
            mask = sum(0xFF << (8 * i) for i in range(4) if (strb >> i) & 1)
            ref[addr] = (ref.get(addr, addr ^ 0x5A5A_0000) & ~mask) | (data & mask)
        else:
            rdata, _ = await cpu_access(dut, addr, False)
            expect = ref.get(addr, addr ^ 0x5A5A_0000)
            assert rdata == expect, f"read 0x{addr:08x}: got 0x{rdata:08x}, expected 0x{expect:08x}"
    assert slave.mem == ref
    assert slave.max_outstanding <= 1, "bridge issued a read and a write at the same time"
