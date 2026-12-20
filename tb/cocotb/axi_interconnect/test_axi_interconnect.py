"""
Cocotb suite for axi_interconnect_1m2s (1 AXI4-Lite master, 2 slaves).
Map: 0x0000_xxxx -> m0 (DMEM), 0x8000_xxxx -> m1 (AES-256), anything else -> internal DECERR slave.
AW/W/AR are routed combinationally from the address; B/R are returned only after the tracker registers the
target, so every check here waits on the VALID/READY handshake instead of sampling after a fixed delay.
Each cycle samples the stable pre-edge values at the falling edge (the values the RTL fires on at the next
rising edge) and drives new inputs 1 ns after that rising edge.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

RESP_OKAY = 0
RESP_DECERR = 3
TIMEOUT_CYCLES = 50


class SlaveModel:
    """Reactive AXI4-Lite slave on one interconnect port: optional READY stall, one-cycle B/R latency."""

    def __init__(self, dut, prefix, read_tag, stall=0):
        self.dut = dut
        self.p = prefix
        self.read_tag = read_tag
        self.stall = stall
        self.writes = []
        self.reads = []
        self.aw_seen = 0
        self.ar_seen = 0

    def sig(self, name):
        return getattr(self.dut, f"{self.p}_axi_{name}")

    def reset_outputs(self):
        for name in ("awready", "wready", "bvalid", "arready", "rvalid"):
            self.sig(name).value = 0
        self.sig("bresp").value = 0
        self.sig("rresp").value = 0
        self.sig("rdata").value = 0

    async def run(self):
        aw = w = ar = None
        aw_wait = w_wait = ar_wait = 0
        while True:
            await sample_cycle(self.dut)
            awv, wv, arv = int(self.sig("awvalid").value), int(self.sig("wvalid").value), int(self.sig("arvalid").value)
            if awv:
                self.aw_seen += 1
            if arv:
                self.ar_seen += 1
            aw_fire = awv and int(self.sig("awready").value)
            w_fire = wv and int(self.sig("wready").value)
            ar_fire = arv and int(self.sig("arready").value)
            b_fire = int(self.sig("bvalid").value) and int(self.sig("bready").value)
            r_fire = int(self.sig("rvalid").value) and int(self.sig("rready").value)
            awaddr, wdata, wstrb = int(self.sig("awaddr").value), int(self.sig("wdata").value), int(self.sig("wstrb").value)
            araddr = int(self.sig("araddr").value)
            await next_cycle(self.dut)

            if aw_fire:
                aw = awaddr
            if w_fire:
                w = (wdata, wstrb)
            if ar_fire:
                ar = araddr
            if b_fire:
                self.sig("bvalid").value = 0
            if r_fire:
                self.sig("rvalid").value = 0

            aw_wait = aw_wait + 1 if (awv and aw is None and not aw_fire) else 0
            w_wait = w_wait + 1 if (wv and w is None and not w_fire) else 0
            ar_wait = ar_wait + 1 if (arv and ar is None and not ar_fire) else 0
            self.sig("awready").value = int(aw is None and aw_wait >= self.stall and not aw_fire)
            self.sig("wready").value = int(w is None and w_wait >= self.stall and not w_fire)
            self.sig("arready").value = int(ar is None and ar_wait >= self.stall and not ar_fire)

            if aw is not None and w is not None and not int(self.sig("bvalid").value):
                self.writes.append((aw, w[0], w[1]))
                self.sig("bresp").value = RESP_OKAY
                self.sig("bvalid").value = 1
                aw = w = None
            if ar is not None and not int(self.sig("rvalid").value):
                self.reads.append(ar)
                self.sig("rdata").value = self.read_tag ^ (ar & 0xFFFF)
                self.sig("rresp").value = RESP_OKAY
                self.sig("rvalid").value = 1
                ar = None


async def sample_cycle(dut):
    """Wait for the stable pre-edge point of the current cycle; the caller reads signals right after this."""
    await FallingEdge(dut.aclk)
    await ReadOnly()


async def next_cycle(dut):
    """Advance past the rising edge that acts on the values just sampled, to the drive point."""
    await RisingEdge(dut.aclk)
    await Timer(1, unit="ns")


async def wait_fire(dut, valid, ready, what):
    for _ in range(TIMEOUT_CYCLES):
        await sample_cycle(dut)
        fired = int(valid.value) and int(ready.value)
        await next_cycle(dut)
        if fired:
            return
    raise AssertionError(f"{what}: handshake did not complete within {TIMEOUT_CYCLES} cycles")


async def axi_write(dut, addr, data, strb=0xF):
    dut.s_axi_awaddr.value = addr
    dut.s_axi_awprot.value = 0b001
    dut.s_axi_awvalid.value = 1
    dut.s_axi_wdata.value = data
    dut.s_axi_wstrb.value = strb
    dut.s_axi_wvalid.value = 1
    dut.s_axi_bready.value = 1
    aw_done = w_done = False
    for _ in range(TIMEOUT_CYCLES):
        await sample_cycle(dut)
        aw_now = int(dut.s_axi_awvalid.value) and int(dut.s_axi_awready.value)
        w_now = int(dut.s_axi_wvalid.value) and int(dut.s_axi_wready.value)
        await next_cycle(dut)
        if aw_now:
            aw_done = True
            dut.s_axi_awvalid.value = 0
        if w_now:
            w_done = True
            dut.s_axi_wvalid.value = 0
        if aw_done and w_done:
            break
    assert aw_done and w_done, f"write 0x{addr:08x}: AW/W not accepted"
    for _ in range(TIMEOUT_CYCLES):
        await sample_cycle(dut)
        if int(dut.s_axi_bvalid.value):
            resp = int(dut.s_axi_bresp.value)
            await next_cycle(dut)
            dut.s_axi_bready.value = 0
            return resp
    raise AssertionError(f"write 0x{addr:08x}: no BVALID within {TIMEOUT_CYCLES} cycles")


async def axi_read(dut, addr):
    dut.s_axi_araddr.value = addr
    dut.s_axi_arprot.value = 0b001
    dut.s_axi_arvalid.value = 1
    dut.s_axi_rready.value = 1
    await wait_fire(dut, dut.s_axi_arvalid, dut.s_axi_arready, f"read 0x{addr:08x} AR")
    dut.s_axi_arvalid.value = 0
    for _ in range(TIMEOUT_CYCLES):
        await sample_cycle(dut)
        if int(dut.s_axi_rvalid.value):
            data, resp = int(dut.s_axi_rdata.value), int(dut.s_axi_rresp.value)
            await next_cycle(dut)
            dut.s_axi_rready.value = 0
            return data, resp
    raise AssertionError(f"read 0x{addr:08x}: no RVALID within {TIMEOUT_CYCLES} cycles")


async def setup(dut, stall0=0, stall1=0):
    cocotb.start_soon(Clock(dut.aclk, 10, unit="ns").start())
    s0 = SlaveModel(dut, "m0", 0x1111_0000, stall0)
    s1 = SlaveModel(dut, "m1", 0x3333_0000, stall1)
    s0.reset_outputs()
    s1.reset_outputs()
    for name in ("awvalid", "wvalid", "bready", "arvalid", "rready", "awaddr", "wdata", "wstrb", "araddr",
                 "awprot", "arprot"):
        getattr(dut, f"s_axi_{name}").value = 0
    dut.aresetn.value = 0
    for _ in range(3):
        await RisingEdge(dut.aclk)
    await Timer(1, unit="ns")
    dut.aresetn.value = 1
    await RisingEdge(dut.aclk)
    await Timer(1, unit="ns")
    cocotb.start_soon(s0.run())
    cocotb.start_soon(s1.run())
    return s0, s1


@cocotb.test()
async def test_interconnect_reset_idle(dut):
    """After reset no channel is valid on either side."""
    await setup(dut)
    await sample_cycle(dut)
    for name in ("m0_axi_awvalid", "m0_axi_wvalid", "m0_axi_arvalid", "m1_axi_awvalid", "m1_axi_wvalid",
                 "m1_axi_arvalid", "s_axi_bvalid", "s_axi_rvalid"):
        assert int(getattr(dut, name).value) == 0, f"{name} high after reset"


@cocotb.test()
async def test_interconnect_route_slave0(dut):
    """0x0000_0010 reaches m0 only, with OKAY and m0 read data."""
    s0, s1 = await setup(dut)
    assert await axi_write(dut, 0x0000_0010, 0xAABBCCDD) == RESP_OKAY
    data, resp = await axi_read(dut, 0x0000_0010)
    assert resp == RESP_OKAY and data == (0x1111_0000 ^ 0x0010), f"m0 read returned 0x{data:08x}"
    assert s0.writes == [(0x0000_0010, 0xAABBCCDD, 0xF)] and s0.reads == [0x0000_0010]
    assert s1.aw_seen == 0 and s1.ar_seen == 0, "m1 saw a slave-0 transaction"


@cocotb.test()
async def test_interconnect_route_slave1(dut):
    """0x8000_0004 reaches m1 only, with OKAY and m1 read data."""
    s0, s1 = await setup(dut)
    assert await axi_write(dut, 0x8000_0004, 0x55667788) == RESP_OKAY
    data, resp = await axi_read(dut, 0x8000_0004)
    assert resp == RESP_OKAY and data == (0x3333_0000 ^ 0x0004), f"m1 read returned 0x{data:08x}"
    assert s1.writes == [(0x8000_0004, 0x55667788, 0xF)] and s1.reads == [0x8000_0004]
    assert s0.aw_seen == 0 and s0.ar_seen == 0, "m0 saw a slave-1 transaction"


@cocotb.test()
async def test_interconnect_decerr_unmapped(dut):
    """Unmapped addresses complete with DECERR, rdata 0, and never reach a slave."""
    s0, s1 = await setup(dut)
    for addr in (0x1000_0000, 0x4000_0000, 0x9000_0000, 0xFFFF_0000):
        assert await axi_write(dut, addr, 0xDEADBEEF) == RESP_DECERR, f"write 0x{addr:08x} not DECERR"
        data, resp = await axi_read(dut, addr)
        assert resp == RESP_DECERR and data == 0, f"read 0x{addr:08x}: resp={resp} data=0x{data:08x}"
    assert s0.aw_seen == s0.ar_seen == s1.aw_seen == s1.ar_seen == 0, "a slave saw an unmapped access"


@cocotb.test()
async def test_interconnect_boundary_decode(dut):
    """Last word of each window is routed; the first word past each window is DECERR."""
    s0, s1 = await setup(dut)
    assert await axi_write(dut, 0x0000_FFFC, 1) == RESP_OKAY
    assert await axi_write(dut, 0x8000_FFFC, 2) == RESP_OKAY
    for addr in (0x0001_0000, 0x7FFF_FFFC, 0x8001_0000):
        assert await axi_write(dut, addr, 3) == RESP_DECERR, f"write 0x{addr:08x} not DECERR"
        _, resp = await axi_read(dut, addr)
        assert resp == RESP_DECERR, f"read 0x{addr:08x} not DECERR"
    assert [w[0] for w in s0.writes] == [0x0000_FFFC] and [w[0] for w in s1.writes] == [0x8000_FFFC]


@cocotb.test()
async def test_interconnect_byte_strobes(dut):
    """WSTRB passes through unchanged to the selected slave."""
    s0, s1 = await setup(dut)
    for strb in (0x1, 0x2, 0x4, 0x8, 0x3, 0xC):
        assert await axi_write(dut, 0x0000_0020, 0xCAFEBABE, strb) == RESP_OKAY
    assert [w[2] for w in s0.writes] == [0x1, 0x2, 0x4, 0x8, 0x3, 0xC]


@cocotb.test()
async def test_interconnect_backpressure_random(dut):
    """Randomised mix of S0/S1/unmapped accesses with stalling slaves keeps routing and responses correct."""
    s0, s1 = await setup(dut, stall0=2, stall1=3)
    rng = random.Random(0xA5E5)
    exp0, exp1 = [], []
    for _ in range(40):
        region = rng.choice(("s0", "s1", "bad"))
        off = rng.randrange(0, 0x4000) * 4
        addr = {"s0": off, "s1": 0x8000_0000 | off, "bad": 0x2000_0000 | off}[region]
        if rng.random() < 0.5:
            data = rng.getrandbits(32)
            resp = await axi_write(dut, addr, data)
            assert resp == (RESP_DECERR if region == "bad" else RESP_OKAY), f"write 0x{addr:08x} resp={resp}"
            if region == "s0":
                exp0.append((addr, data, 0xF))
            elif region == "s1":
                exp1.append((addr, data, 0xF))
        else:
            data, resp = await axi_read(dut, addr)
            if region == "bad":
                assert resp == RESP_DECERR and data == 0
            else:
                tag = 0x1111_0000 if region == "s0" else 0x3333_0000
                assert resp == RESP_OKAY and data == tag ^ (addr & 0xFFFF), f"read 0x{addr:08x} = 0x{data:08x}"
    assert s0.writes == exp0 and s1.writes == exp1
