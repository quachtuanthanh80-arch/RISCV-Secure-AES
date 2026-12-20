// File: tb/verilator/tb_xbar_gate3.cpp
// Gate 3 interconnect test verifying DECERR, SLVERR routing, and live axi_interconnect_sva.

#include <cstdint>
#include <iostream>
#include <string>

#include "Vtb_xbar_wrap.h"
#include "verilated.h"

static constexpr uint8_t RESP_OKAY   = 0u;
static constexpr uint8_t RESP_SLVERR = 2u;
static constexpr uint8_t RESP_DECERR = 3u;

static constexpr uint32_t C3_KEY[8] = {
    0x00010203u, 0x04050607u, 0x08090a0bu, 0x0c0d0e0fu,
    0x10111213u, 0x14151617u, 0x18191a1bu, 0x1c1d1e1fu
};
static constexpr uint32_t C3_PT[4] = {
    0x00112233u, 0x44556677u, 0x8899aabbu, 0xccddeeffu
};
static constexpr uint32_t C3_CT[4] = {
    0x8ea2b7cau, 0x516745bfu, 0xeafc4990u, 0x4b496089u
};

static int g_checks = 0;
static int g_fails = 0;

static void check(bool cond, const std::string& msg) {
    g_checks++;
    if (!cond) {
        g_fails++;
        std::cerr << "[FAIL] " << msg << "\n";
    }
}

class XbarHarness {
public:
    Vtb_xbar_wrap dut;

    XbarHarness() {
        dut.aclk = 0;
        dut.aresetn = 0;
        dut.s_axi_awaddr = 0;
        dut.s_axi_awprot = 1;
        dut.s_axi_awvalid = 0;
        dut.s_axi_wdata = 0;
        dut.s_axi_wstrb = 0;
        dut.s_axi_wvalid = 0;
        dut.s_axi_bready = 0;
        dut.s_axi_araddr = 0;
        dut.s_axi_arprot = 1;
        dut.s_axi_arvalid = 0;
        dut.s_axi_rready = 0;
        dut.eval();
    }

    void tick() {
        dut.aclk = 0;
        dut.eval();
        dut.aclk = 1;
        dut.eval();
    }

    void reset(int n = 10) {
        dut.aresetn = 0;
        dut.s_axi_awvalid = 0;
        dut.s_axi_wvalid = 0;
        dut.s_axi_bready = 0;
        dut.s_axi_arvalid = 0;
        dut.s_axi_rready = 0;
        for (int i = 0; i < n; ++i) tick();
        dut.aresetn = 1;
        tick();
    }

    uint8_t wr(uint32_t addr, uint32_t data, int aw_delay = 0, int w_delay = 0, int b_stall = 0) {
        bool aw_sent = false, w_sent = false, aw_done = false, w_done = false;
        int cyc = 0;
        dut.s_axi_bready = (b_stall == 0) ? 1 : 0;

        int guard = 0;
        while (!(aw_done && w_done)) {
            if (!aw_sent && cyc >= aw_delay) {
                dut.s_axi_awaddr = addr;
                dut.s_axi_awvalid = 1;
                aw_sent = true;
            }
            if (!w_sent && cyc >= w_delay) {
                dut.s_axi_wdata = data;
                dut.s_axi_wstrb = 0xF;
                dut.s_axi_wvalid = 1;
                w_sent = true;
            }
            dut.eval();
            bool aw_fire = aw_sent && !aw_done && dut.s_axi_awready;
            bool w_fire  = w_sent && !w_done && dut.s_axi_wready;
            tick();
            cyc++;
            if (aw_fire) { dut.s_axi_awvalid = 0; aw_done = true; }
            if (w_fire)  { dut.s_axi_wvalid = 0; w_done = true; }
            if (++guard > 64) { check(false, "XBAR write handshake timeout"); return 0xFF; }
        }
        guard = 0;
        while (!dut.s_axi_bvalid) {
            tick();
            if (++guard > 64) { check(false, "XBAR BVALID timeout"); return 0xFF; }
        }
        uint8_t resp = dut.s_axi_bresp;
        for (int i = 0; i < b_stall; ++i) {
            check(dut.s_axi_bvalid == 1 && dut.s_axi_bresp == resp, "XBAR B channel held stable");
            tick();
        }
        dut.s_axi_bready = 1;
        tick();
        dut.s_axi_bready = 0;
        return resp;
    }

    uint32_t rd(uint32_t addr, uint8_t* resp_out = nullptr, int r_stall = 0) {
        dut.s_axi_araddr = addr;
        dut.s_axi_arvalid = 1;
        dut.s_axi_rready = (r_stall == 0) ? 1 : 0;
        int guard = 0;
        while (true) {
            dut.eval();
            bool ar_fire = dut.s_axi_arready != 0;
            tick();
            if (ar_fire) { dut.s_axi_arvalid = 0; break; }
            if (++guard > 64) { check(false, "XBAR ARREADY timeout"); return 0; }
        }
        guard = 0;
        while (!dut.s_axi_rvalid) {
            tick();
            if (++guard > 64) { check(false, "XBAR RVALID timeout"); return 0; }
        }
        uint32_t val = dut.s_axi_rdata;
        uint8_t resp = dut.s_axi_rresp;
        for (int i = 0; i < r_stall; ++i) {
            check(dut.s_axi_rvalid == 1 && dut.s_axi_rdata == val && dut.s_axi_rresp == resp, "XBAR R channel held stable");
            tick();
        }
        dut.s_axi_rready = 1;
        tick();
        dut.s_axi_rready = 0;
        if (resp_out) *resp_out = resp;
        return val;
    }
};

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    XbarHarness tb;
    tb.reset();

    // 1. DECERR on unmapped addresses under AW/W skew and BREADY/RREADY backpressure
    uint32_t unmapped[] = {0x10000000u, 0x40000000u, 0x7FFF0000u, 0xFFFF0000u};
    for (int i = 0; i < 4; ++i) {
        uint8_t br = tb.wr(unmapped[i], 0xAABBCCDDu, i % 3, (i + 1) % 3, 3);
        check(br == RESP_DECERR, "XBAR unmapped write returns DECERR");
        uint8_t rr = 0;
        uint32_t rv = tb.rd(unmapped[i], &rr, 4);
        check(rr == RESP_DECERR && rv == 0u, "XBAR unmapped read returns DECERR & rdata=0");
    }

    // 2. DMEM SLVERR for unaligned & OOR (>4KB)
    check(tb.wr(0x00000001u, 0x12345678u) == RESP_SLVERR, "DMEM unaligned write SLVERR");
    {
        uint8_t rr = 0;
        check(tb.rd(0x00000002u, &rr) == 0u && rr == RESP_SLVERR, "DMEM unaligned read SLVERR");
        check(tb.wr(0x00001000u, 0x12345678u) == RESP_SLVERR, "DMEM OOR write SLVERR");
        check(tb.rd(0x00001000u, &rr) == 0u && rr == RESP_SLVERR, "DMEM OOR read SLVERR");
    }

    // 3. AES-256 SLVERR routed through interconnect
    check(tb.wr(0x80000002u, 0xDEADu) == RESP_SLVERR, "AES unaligned write via XBAR SLVERR");
    {
        uint8_t rr = 0;
        check(tb.rd(0x80000050u, &rr) == 0u && rr == RESP_SLVERR, "AES OOR read via XBAR SLVERR");
    }

    // 4. Interleaved DMEM R/W and AES-256 FIPS-197 C.3 encryption
    check(tb.wr(0x00000100u, 0x55AA1234u, 0, 2, 2) == RESP_OKAY, "DMEM write 0x100");
    for (int i = 0; i < 8; ++i) check(tb.wr(0x80000000u + 4u * i, C3_KEY[i], 2, 0, 1) == RESP_OKAY, "AES KEY via XBAR");
    for (int i = 0; i < 4; ++i) check(tb.wr(0x80000020u + 4u * i, C3_PT[i], 0, 0, 2) == RESP_OKAY, "AES DIN via XBAR");
    check(tb.wr(0x80000040u, 0x19u) == RESP_OKAY, "AES START via XBAR");

    uint8_t rr = 0;
    check(tb.rd(0x00000100u, &rr, 2) == 0x55AA1234u && rr == RESP_OKAY, "DMEM readback while AES busy");

    uint32_t st = 0;
    for (int p = 0; p < 64; ++p) {
        st = tb.rd(0x80000044u, &rr);
        if ((st & 0x2u) && !(st & 0x1u)) break;
    }
    check((st & 0x2u) && !(st & 0x8u), "AES DONE via XBAR");
    for (int i = 0; i < 4; ++i) {
        check(tb.rd(0x80000030u + 4u * i, &rr, 3) == C3_CT[i] && rr == RESP_OKAY, "AES C3 DOUT via XBAR");
    }

    std::cout << "GATE3_XBAR_SUMMARY checks=" << g_checks << " fails=" << g_fails << "\n";
    if (g_fails == 0) {
        std::cout << "TB_RESULT: GATE3_XBAR_PASS\n";
        return 0;
    }
    std::cout << "TB_RESULT: GATE3_XBAR_FAIL\n";
    return 1;
}
