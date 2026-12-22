// tb_aes256_fi_demo.cpp
// Live fault demo of aes256_axi through its AXI port only: one transient fault recovers, a held fault zeroizes.

#include <cstdint>
#include <cstdio>

#include "Vaes256_axi.h"
#include "verilated.h"

static constexpr uint32_t BASE = 0x80000000u, DIN = BASE + 0x20u, DOUT = BASE + 0x30u;
static constexpr uint32_t CTRL = BASE + 0x40u, STATUS = BASE + 0x44u, FI_CTRL = BASE + 0x4Cu;
static constexpr uint32_t START_IRQ_RETRY = 0x19u, FI_DATA_BIT = 0x4u;
static constexpr uint32_t DONE = 1u << 1, RETRY_OCCURRED = 1u << 2, FAULT_ALERT = 1u << 3, ZEROIZED = 1u << 6;

// NIST FIPS 197 Appendix C.3
static const uint32_t KEY[8] = {0x00010203, 0x04050607, 0x08090a0b, 0x0c0d0e0f, 0x10111213, 0x14151617, 0x18191a1b, 0x1c1d1e1f};
static const uint32_t PT[4] = {0x00112233, 0x44556677, 0x8899aabb, 0xccddeeff};
static const uint32_t CT[4] = {0x8ea2b7ca, 0x516745bf, 0xeafc4990, 0x4b496089};

struct Bus {
    Vaes256_axi dut;
    bool timeout = false;

    void tick() { dut.aclk = 0; dut.eval(); dut.aclk = 1; dut.eval(); }

    void reset() {
        dut.aresetn = 0;
        dut.s_axi_awvalid = dut.s_axi_wvalid = dut.s_axi_arvalid = 0;
        dut.s_axi_bready = dut.s_axi_rready = 1;
        for (int i = 0; i < 4; ++i) tick();
        dut.aresetn = 1;
        tick();
    }

    void write(uint32_t addr, uint32_t data) {
        dut.s_axi_awaddr = addr; dut.s_axi_wdata = data; dut.s_axi_wstrb = 0xF;
        dut.s_axi_awvalid = dut.s_axi_wvalid = 1;
        dut.eval();
        for (int i = 0; !(dut.s_axi_awready && dut.s_axi_wready); ++i) { if (i > 50) { timeout = true; return; } tick(); }
        tick();
        dut.s_axi_awvalid = dut.s_axi_wvalid = 0;
        tick();  // B handshake: BREADY is held high
    }

    uint32_t read(uint32_t addr) {
        dut.s_axi_araddr = addr; dut.s_axi_arvalid = 1;
        dut.eval();
        for (int i = 0; !dut.s_axi_arready; ++i) { if (i > 50) { timeout = true; return 0; } tick(); }
        tick();
        dut.s_axi_arvalid = 0;
        const uint32_t data = dut.s_axi_rdata;
        tick();
        return data;
    }
};

static bool scenario(Bus& bus, const char* name, int fault) {
    bus.reset();
    for (int i = 0; i < 8; ++i) bus.write(BASE + 4 * i, KEY[i]);
    for (int i = 0; i < 4; ++i) bus.write(DIN + 4 * i, PT[i]);
    bus.write(CTRL, START_IRQ_RETRY);
    if (fault) {
        for (int i = 0; i < 4; ++i) bus.tick();
        bus.write(FI_CTRL, FI_DATA_BIT);
        if (fault == 1) bus.write(FI_CTRL, 0);
    }
    uint32_t status = 0;
    for (int i = 0; i < 40 && !(status & (DONE | FAULT_ALERT)); ++i) status = bus.read(STATUS);
    uint32_t out[4];
    bool golden = true, zero = true;
    for (int i = 0; i < 4; ++i) {
        out[i] = bus.read(DOUT + 4 * i);
        golden = golden && out[i] == CT[i];
        zero = zero && out[i] == 0;
    }
    const bool retry = status & RETRY_OCCURRED, alert = status & FAULT_ALERT, zeroized = status & ZEROIZED, irq = bus.dut.irq;
    const bool ok = !bus.timeout && (fault == 2 ? (zero && alert && zeroized && irq) : (golden && !alert && !irq && retry == (fault == 1)));
    std::printf("DEMO_%s DOUT=%08x%08x%08x%08x RETRY_OCCURRED=%d FAULT_ALERT=%d ZEROIZED=%d IRQ=%d %s\n",
                name, out[0], out[1], out[2], out[3], retry, alert, zeroized, irq, ok ? "PASS" : "FAIL");
    return ok;
}

int main() {
    Bus bus;
    bool ok = scenario(bus, "NO_FAULT", 0);
    ok = scenario(bus, "TRANSIENT_FAULT", 1) && ok;
    ok = scenario(bus, "HELD_FAULT", 2) && ok;
    std::printf("FI_DEMO_%s\n", ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}
