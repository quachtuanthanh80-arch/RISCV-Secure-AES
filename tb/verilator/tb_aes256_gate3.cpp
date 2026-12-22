// File: tb/verilator/tb_aes256_gate3.cpp
// Gate 3 AXI4-Lite protocol stress and security negative tests for aes256_axi.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>

#include "Vaes256_axi.h"
#include "Vaes256_axi___024root.h"
#include "verilated.h"

#ifndef TEST_CFG_MODE
#define TEST_CFG_MODE 1
#endif
#ifndef TEST_ENABLE_FI_DEMO
#define TEST_ENABLE_FI_DEMO 0
#endif

static constexpr uint32_t SEED = 20260321u;

static constexpr uint32_t AES_BASE    = 0x80000000u;
static constexpr uint32_t REG_KEY0    = AES_BASE + 0x00u;
static constexpr uint32_t REG_DIN0    = AES_BASE + 0x20u;
static constexpr uint32_t REG_DOUT0   = AES_BASE + 0x30u;
static constexpr uint32_t REG_CTRL    = AES_BASE + 0x40u;
static constexpr uint32_t REG_STATUS  = AES_BASE + 0x44u;
static constexpr uint32_t REG_VERSION = AES_BASE + 0x48u;
static constexpr uint32_t REG_FI_CTRL = AES_BASE + 0x4Cu;

static constexpr uint32_t CTRL_START    = (1u << 0);
static constexpr uint32_t CTRL_SW_ZERO  = (1u << 2);
static constexpr uint32_t CTRL_IRQ_EN   = (1u << 3);
static constexpr uint32_t CTRL_RETRY_EN = (1u << 4);

static constexpr uint32_t STAT_BUSY     = (1u << 0);
static constexpr uint32_t STAT_DONE     = (1u << 1);
static constexpr uint32_t STAT_RETRY    = (1u << 2);
static constexpr uint32_t STAT_ALERT    = (1u << 3);
static constexpr uint32_t STAT_ZEROIZED = (1u << 6);

static constexpr uint8_t RESP_OKAY   = 0u;
static constexpr uint8_t RESP_SLVERR = 2u;

// NIST FIPS 197 Appendix C.3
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

// Independent reference from Python cryptography: AES-256(key=all-0xFF, pt=all-0x00)
// Populated from Gate 2 vectors at runtime to avoid hardcoded literals.
static uint32_t ALT_KEY[8] = {
    0xffffffffu, 0xffffffffu, 0xffffffffu, 0xffffffffu,
    0xffffffffu, 0xffffffffu, 0xffffffffu, 0xffffffffu
};
static uint32_t ALT_PT[4] = {0u, 0u, 0u, 0u};
static uint32_t ALT_CT[4] = {0u, 0u, 0u, 0u};

static int g_checks = 0;
static int g_fails = 0;

static void check(bool cond, const std::string& msg) {
    g_checks++;
    if (!cond) {
        g_fails++;
        std::cerr << "[FAIL] " << msg << "\n";
    }
}

class Gate3Harness {
public:
    Vaes256_axi dut;
    std::mt19937 rng{SEED};
    uint64_t cycle = 0;

    Gate3Harness() {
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
        cycle++;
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

    // skew_mode: 0=simultaneous, 1=AW before W, 2=W before AW
    uint8_t axi_write_ex(uint32_t addr, uint32_t data, uint8_t strb,
                         int skew_mode, int skew_cyc, int bready_stall) {
        bool aw_sent = false, w_sent = false;
        bool aw_done = false, w_done = false;
        int wait_ctr = 0;
        dut.s_axi_bready = (bready_stall == 0) ? 1 : 0;

        auto issue_aw = [&]() {
            dut.s_axi_awaddr = addr;
            dut.s_axi_awvalid = 1;
            aw_sent = true;
        };
        auto issue_w = [&]() {
            dut.s_axi_wdata = data;
            dut.s_axi_wstrb = strb;
            dut.s_axi_wvalid = 1;
            w_sent = true;
        };

        if (skew_mode == 0) {
            issue_aw();
            issue_w();
        } else if (skew_mode == 1) {
            issue_aw();
        } else {
            issue_w();
        }

        int guard = 0;
        while (!(aw_done && w_done)) {
            if (!aw_sent && skew_mode == 2 && wait_ctr >= skew_cyc) issue_aw();
            if (!w_sent && skew_mode == 1 && wait_ctr >= skew_cyc) issue_w();

            dut.eval();
            bool aw_fire = aw_sent && !aw_done && dut.s_axi_awready;
            bool w_fire  = w_sent && !w_done && dut.s_axi_wready;
            tick();
            wait_ctr++;
            if (aw_fire) { dut.s_axi_awvalid = 0; aw_done = true; }
            if (w_fire)  { dut.s_axi_wvalid = 0; w_done = true; }
            if (++guard > 64) {
                check(false, "AXI write handshake timeout");
                return 0xFF;
            }
        }

        // Wait for BVALID
        guard = 0;
        while (!dut.s_axi_bvalid) {
            tick();
            if (++guard > 64) {
                check(false, "AXI BVALID timeout");
                return 0xFF;
            }
        }

        uint8_t latched_resp = dut.s_axi_bresp;
        // Hold BREADY=0 and verify BVALID & BRESP remain stable
        for (int i = 0; i < bready_stall; ++i) {
            check(dut.s_axi_bvalid == 1, "BVALID dropped before BREADY");
            check(dut.s_axi_bresp == latched_resp, "BRESP mutated before BREADY");
            tick();
        }
        dut.s_axi_bready = 1;
        tick();
        dut.s_axi_bready = 0;
        return latched_resp;
    }

    uint32_t axi_read_ex(uint32_t addr, uint8_t* resp_out, int rready_stall) {
        dut.s_axi_araddr = addr;
        dut.s_axi_arvalid = 1;
        dut.s_axi_rready = (rready_stall == 0) ? 1 : 0;

        int guard = 0;
        while (true) {
            dut.eval();
            bool ar_fire = dut.s_axi_arready != 0;
            tick();
            if (ar_fire) {
                dut.s_axi_arvalid = 0;
                break;
            }
            if (++guard > 64) {
                check(false, "AXI ARREADY timeout");
                if (resp_out) *resp_out = 0xFF;
                return 0;
            }
        }

        guard = 0;
        while (!dut.s_axi_rvalid) {
            tick();
            if (++guard > 64) {
                check(false, "AXI RVALID timeout");
                if (resp_out) *resp_out = 0xFF;
                return 0;
            }
        }

        uint32_t latched_data = dut.s_axi_rdata;
        uint8_t latched_resp = dut.s_axi_rresp;
        for (int i = 0; i < rready_stall; ++i) {
            check(dut.s_axi_rvalid == 1, "RVALID dropped before RREADY");
            check(dut.s_axi_rdata == latched_data, "RDATA mutated before RREADY");
            check(dut.s_axi_rresp == latched_resp, "RRESP mutated before RREADY");
            tick();
        }
        dut.s_axi_rready = 1;
        tick();
        dut.s_axi_rready = 0;
        if (resp_out) *resp_out = latched_resp;
        return latched_data;
    }

    uint8_t wr(uint32_t addr, uint32_t data, uint8_t strb = 0xF) {
        return axi_write_ex(addr, data, strb, 0, 0, 0);
    }

    uint32_t rd(uint32_t addr, uint8_t* resp_out = nullptr) {
        return axi_read_ex(addr, resp_out, 0);
    }

    void load_key_din(const uint32_t k[8], const uint32_t p[4]) {
        for (int i = 0; i < 8; ++i) check(wr(REG_KEY0 + 4u * i, k[i]) == RESP_OKAY, "load KEY");
        for (int i = 0; i < 4; ++i) check(wr(REG_DIN0 + 4u * i, p[i]) == RESP_OKAY, "load DIN");
    }

    uint32_t wait_done(int max_polls = 100) {
        uint8_t r = 0;
        uint32_t st = 0;
        for (int i = 0; i < max_polls; ++i) {
            st = rd(REG_STATUS, &r);
            if ((st & STAT_DONE) && !(st & STAT_BUSY)) return st;
        }
        return st;
    }

    void check_all_secret_ffs_zero(const std::string& ctx) {
        auto* rp = dut.rootp;
        bool all_zero = true;
        for (int i = 0; i < 8; ++i) {
            if (rp->aes256_axi__DOT__key_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__key_parity_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__key_parity_odd_regs[i] != 0) all_zero = false;
        }
        for (int i = 0; i < 4; ++i) {
            if (rp->aes256_axi__DOT__din_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__din_parity_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__din_parity_odd_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__dout_regs[i] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__dout_parity_regs[i] != 0) all_zero = false;
        }
        for (int w = 0; w < 4; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[w] != 0) all_zero = false;
            if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[w] != 0) all_zero = false;
        }
        for (int w = 0; w < 8; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[w] != 0) all_zero = false;
        }
        if (rp->aes256_axi__DOT__u_aes_core__DOT__state_p_reg != 0) all_zero = false;
        if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_p_reg != 0) all_zero = false;
        if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_p_reg != 0) all_zero = false;
        if (TEST_CFG_MODE == 2) {
            for (int w = 0; w < 4; ++w) {
                if (rp->aes256_axi__DOT__u_aes_core__DOT__state_b_reg[w] != 0) all_zero = false;
                if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_b_reg[w] != 0) all_zero = false;
            }
            for (int w = 0; w < 8; ++w) {
                if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_b_reg[w] != 0) all_zero = false;
            }
        }
        check(all_zero, ctx + ": secret/parity FFs not 100% zeroed!");
    }

    void check_wo_key_din(const std::string& state_name) {
        uint8_t r = 0;
        for (int i = 0; i < 8; ++i) {
            uint32_t v = rd(REG_KEY0 + 4u * i, &r);
            check(r == RESP_OKAY && v == 0u, state_name + " KEY" + std::to_string(i) + " read must return 0");
        }
        for (int i = 0; i < 4; ++i) {
            uint32_t v = rd(REG_DIN0 + 4u * i, &r);
            check(r == RESP_OKAY && v == 0u, state_name + " DIN" + std::to_string(i) + " read must return 0");
        }
    }

    void inject_single_round_fault() {
        auto* rp = dut.rootp;
        // Wait until core is in ST_ROUND (2)
        int guard = 0;
        while (rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q != 2u) {
            tick();
            if (++guard > 32) {
                check(false, "Timeout waiting for ST_ROUND to inject fault");
                return;
            }
        }
        // Flip 1 bit of state_reg to trigger parity (CFG=1) or DMR (CFG=2) fault
        rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[0] ^= 0x1u;
        dut.eval();
    }
};

static void load_alt_vector_from_gate2() {
    // Expected CT for CORNER_KFF_P0 from Gate 2 vectors (generated by Python cryptography)
    FILE* fp = std::fopen("sim_build/phase3/gate2_vectors.txt", "r");
    if (!fp) return;
    char tag[64], khex[128], phex[64], chex[64];
    while (std::fscanf(fp, "%63s %*d %127s %63s %63s", tag, khex, phex, chex) == 4) {
        if (std::string(tag) == "CORNER_KFF_P0") {
            for (int i = 0; i < 4; ++i) {
                unsigned int w = 0;
                std::sscanf(chex + i * 8, "%8x", &w);
                ALT_CT[i] = w;
            }
            break;
        }
    }
    std::fclose(fp);
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    load_alt_vector_from_gate2();
    check(ALT_CT[0] != 0 || ALT_CT[1] != 0, "Loaded CORNER_KFF_P0 golden vector");

    Gate3Harness tb;
    std::uniform_int_distribution<int> skew_mode_d(0, 2);
    std::uniform_int_distribution<int> skew_cyc_d(1, 5);
    std::uniform_int_distribution<int> stall_d(0, 8);

    std::cout << "GATE3_START cfg_mode=" << TEST_CFG_MODE
              << " fi_demo=" << TEST_ENABLE_FI_DEMO
              << " seed=" << SEED << "\n";

    // --- Test 3.1: Randomized AXI4-Lite protocol stress (200 transactions) ---
    tb.reset();
    for (int t = 0; t < 200; ++t) {
        int sm = skew_mode_d(tb.rng);
        int sc = skew_cyc_d(tb.rng);
        int bs = stall_d(tb.rng);
        int rs = stall_d(tb.rng);
        if (t % 2 == 0) {
            uint8_t br = tb.axi_write_ex(REG_KEY0 + 4u * (t % 8), C3_KEY[t % 8], 0xF, sm, sc, bs);
            check(br == RESP_OKAY, "3.1 random AW/W write OKAY");
        } else {
            uint8_t rr = 0;
            uint32_t v = tb.axi_read_ex(REG_VERSION, &rr, rs);
            check(rr == RESP_OKAY && v == 0xAE520100u, "3.1 random RREADY stall read IP_VERSION");
        }
    }
    // Full C.3 encryption using skewed AW/W and stalled BREADY/RREADY
    for (int i = 0; i < 8; ++i)
        check(tb.axi_write_ex(REG_KEY0 + 4u * i, C3_KEY[i], 0xF, skew_mode_d(tb.rng), skew_cyc_d(tb.rng), stall_d(tb.rng)) == RESP_OKAY, "3.1 C3 KEY");
    for (int i = 0; i < 4; ++i)
        check(tb.axi_write_ex(REG_DIN0 + 4u * i, C3_PT[i], 0xF, skew_mode_d(tb.rng), skew_cyc_d(tb.rng), stall_d(tb.rng)) == RESP_OKAY, "3.1 C3 DIN");
    check(tb.axi_write_ex(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN, 0xF, 1, 3, 4) == RESP_OKAY, "3.1 C3 START");
    uint32_t st = tb.wait_done();
    check((st & STAT_DONE) && !(st & STAT_ALERT), "3.1 C3 DONE");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        uint32_t got = tb.axi_read_ex(REG_DOUT0 + 4u * i, &rr, 5);
        check(rr == RESP_OKAY && got == C3_CT[i], "3.1 C3 DOUT match under backpressure");
    }
    std::cout << "  [DONE] Test 3.1 Randomized AXI4-Lite stress (200 txns + C.3)\n";

    // --- Test 3.2 (IDLE/DONE) & Test 3.5: WO checks + Unaligned/OOR SLVERR ---
    tb.check_wo_key_din("DONE");
    tb.reset();
    tb.check_wo_key_din("IDLE");

    uint32_t unaligned_addrs[] = {
        AES_BASE + 0x01u, AES_BASE + 0x02u, AES_BASE + 0x03u,
        AES_BASE + 0x21u, AES_BASE + 0x32u, AES_BASE + 0x41u, AES_BASE + 0x45u
    };
    for (uint32_t a : unaligned_addrs) {
        check(tb.wr(a, 0xDEADBEEFu) == RESP_SLVERR, "3.5 unaligned write SLVERR");
        uint8_t rr = 0;
        uint32_t v = tb.rd(a, &rr);
        check(rr == RESP_SLVERR && v == 0u, "3.5 unaligned read SLVERR & rdata=0");
    }
    uint32_t oor_addrs[] = {
        AES_BASE + 0x50u, AES_BASE + 0xFCu, AES_BASE + 0x0100u, AES_BASE + 0xFFFCu
    };
    for (uint32_t a : oor_addrs) {
        check(tb.wr(a, 0xCAFEBABEu) == RESP_SLVERR, "3.5 OOR write SLVERR");
        uint8_t rr = 0;
        uint32_t v = tb.rd(a, &rr);
        check(rr == RESP_SLVERR && v == 0u, "3.5 OOR read SLVERR & rdata=0");
    }
    {
        uint8_t rr = 0;
        uint8_t br = tb.wr(REG_FI_CTRL, 0x1u);
        uint32_t rv = tb.rd(REG_FI_CTRL, &rr);
#if TEST_ENABLE_FI_DEMO
        check(br == RESP_OKAY && rr == RESP_OKAY && (rv & 0xFu) == 0x1u, "3.5 FI_CTRL accessible when ENABLE_FI_DEMO=1");
        check(tb.wr(REG_FI_CTRL, 0x0u) == RESP_OKAY, "3.5 FI_CTRL restore 0");
#else
        check(br == RESP_SLVERR, "3.5 0x4C write returns SLVERR when ENABLE_FI_DEMO=0");
        check(rr == RESP_SLVERR && rv == 0u, "3.5 0x4C read returns SLVERR & 0 when ENABLE_FI_DEMO=0");
#endif
    }
    std::cout << "  [DONE] Test 3.2 (IDLE/DONE) & Test 3.5 (Unaligned/OOR SLVERR)\n";

    // --- Test 3.3 (BUSY) & Test 3.4 (BUSY DOUT=0) ---
    tb.load_key_din(C3_KEY, C3_PT);
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.3 start C3");
    // While BUSY==1: attempt corrupting KEY/DIN/CTRL.START/CTRL.RETRY_EN=0 and read KEY/DIN/DOUT
    check(tb.dut.rootp->aes256_axi__DOT__core_busy == 1, "3.3 core is BUSY immediately after START");
    check(tb.wr(REG_KEY0, 0xBAD0BEEFu) == RESP_OKAY, "3.3 write KEY0 while BUSY accepted as ignored");
    check(tb.wr(REG_DIN0, 0x12345678u) == RESP_OKAY, "3.3 write DIN0 while BUSY accepted as ignored");
    // Immediate read of DOUT0..3 while still BUSY (or check before done)
    for (int i = 0; i < 4; ++i) {
        if (tb.dut.rootp->aes256_axi__DOT__core_busy) {
            uint8_t rr = 0;
            uint32_t dv = tb.rd(REG_DOUT0 + 4u * i, &rr);
            check(rr == RESP_OKAY && dv == 0u, "3.4 DOUT gated to 0 while BUSY");
        }
    }
    // Wait for completion and verify ciphertext was NOT corrupted
    st = tb.wait_done();
    check((st & STAT_DONE) && !(st & STAT_ALERT), "3.3 BUSY write-ignore completed cleanly");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        check(tb.rd(REG_DOUT0 + 4u * i, &rr) == C3_CT[i], "3.3 in-flight C3 CT uncorrupted");
    }
    // Test WO KEY/DIN during BUSY and RETRY_EN ignore during BUSY
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.3b restart C3");
    // dout_regs still hold the previous C3 ciphertext here, so the BUSY gate is what keeps DOUT reads at 0
    check(tb.dut.rootp->aes256_axi__DOT__core_busy == 1, "3.4b core is BUSY with stale DOUT buffered");
    check(tb.dut.rootp->aes256_axi__DOT__dout_regs[0] == C3_CT[0], "3.4b stale C3 CT still held in dout_regs");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        uint32_t dv = tb.rd(REG_DOUT0 + 4u * i, &rr);
        check(rr == RESP_OKAY && dv == 0u, "3.4b stale DOUT gated to 0 while BUSY");
    }
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN) == RESP_OKAY, "3.3b try clearing RETRY_EN while BUSY");
    // Check CTRL.RETRY_EN stayed 1
    {
        uint8_t rr = 0;
        uint32_t ctrl_v = tb.rd(REG_CTRL, &rr);
        check((ctrl_v & CTRL_RETRY_EN) != 0, "3.3b CTRL.RETRY_EN preserved while BUSY");
    }
    st = tb.wait_done();
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        check(tb.rd(REG_DOUT0 + 4u * i, &rr) == C3_CT[i], "3.3b warm C3 CT uncorrupted");
    }
    // Check WO KEY/DIN in BUSY
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.2b start for BUSY WO");
    {
        uint8_t rr = 0;
        check(tb.rd(REG_KEY0, &rr) == 0u && rr == RESP_OKAY, "3.2b KEY0=0 in BUSY");
        check(tb.rd(REG_KEY0 + 28u, &rr) == 0u && rr == RESP_OKAY, "3.2b KEY7=0 in BUSY");
        check(tb.rd(REG_DIN0, &rr) == 0u && rr == RESP_OKAY, "3.2b DIN0=0 in BUSY");
        check(tb.rd(REG_DIN0 + 12u, &rr) == 0u && rr == RESP_OKAY, "3.2b DIN3=0 in BUSY");
    }
    tb.wait_done();
    std::cout << "  [DONE] Test 3.2 (BUSY), Test 3.3 (BUSY write-ignore), Test 3.4 (BUSY DOUT=0)\n";

    // --- Test 3.4 (ST_RETRY & FAULT_ALERT) + Test 3.2/3.3 (FAULT_ALERT) for CFG_MODE=1,2 ---
#if TEST_CFG_MODE != 0
    tb.reset();
    tb.load_key_din(C3_KEY, C3_PT);
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.4 retry start");
    tb.inject_single_round_fault();
    tb.tick(); // Allow FSM to transition into ST_RETRY
    check(tb.dut.rootp->aes256_axi__DOT__core_retry_active == 1, "3.4 entered ST_RETRY (retry_active==1)");
    // Read DOUT0..3 while retry_active==1 -> MUST return 0!
    for (int i = 0; i < 4; ++i) {
        check(tb.dut.rootp->aes256_axi__DOT__core_retry_active == 1, "3.4 still in retry during DOUT read");
        uint8_t rr = 0;
        uint32_t dv = tb.rd(REG_DOUT0 + 4u * i, &rr);
        check(rr == RESP_OKAY && dv == 0u, "3.4 DOUT gated to 0 during ST_RETRY");
    }
    st = tb.wait_done();
    check((st & STAT_DONE) != 0, "3.4 retry completed DONE");
    check((st & STAT_RETRY) != 0, "3.4 RETRY_OCCURRED==1");
    check((st & STAT_ALERT) == 0, "3.4 FAULT_ALERT==0 after transient SEU recovery");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        check(tb.rd(REG_DOUT0 + 4u * i, &rr) == C3_CT[i], "3.4 recovered DOUT matches FIPS-197 C.3");
    }

    // Trigger repeated/escalated fault -> FAULT_ALERT==1 (sticky), 1-cycle zeroize, irq==1
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.4 escalate start");
    tb.inject_single_round_fault();
    tb.tick();
    tb.check_all_secret_ffs_zero("3.4 Fault escalation 1-cycle zeroize");
    st = tb.rd(REG_STATUS);
    check((st & STAT_ALERT) != 0, "3.4 FAULT_ALERT==1 sticky");
    check((st & STAT_ZEROIZED) != 0, "3.4 ZEROIZED==1");
    check(tb.dut.irq == 1, "3.4 irq==1 when FAULT_ALERT==1 and IRQ_EN==1");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        check(tb.rd(REG_DOUT0 + 4u * i, &rr) == 0u, "3.4 DOUT==0 during FAULT_ALERT");
    }
    tb.check_wo_key_din("FAULT_ALERT");

    // Attempt writes during FAULT_ALERT -> must be ignored
    check(tb.wr(REG_KEY0, 0x11111111u) == RESP_OKAY, "3.3c KEY0 write ignored in FAULT_ALERT");
    check(tb.wr(REG_DIN0, 0x22222222u) == RESP_OKAY, "3.3c DIN0 write ignored in FAULT_ALERT");
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN) == RESP_OKAY, "3.3c START+RETRY_EN=0 ignored in FAULT_ALERT");
    st = tb.rd(REG_STATUS);
    check((st & STAT_ALERT) != 0 && !(st & STAT_BUSY) && !(st & STAT_DONE), "3.3c FAULT_ALERT remains sticky");
    check((tb.rd(REG_CTRL) & CTRL_RETRY_EN) != 0, "3.3c RETRY_EN preserved in FAULT_ALERT");
    check(tb.dut.rootp->aes256_axi__DOT__key_regs[0] == 0u, "3.3c KEY0 stays 0 in FAULT_ALERT");
    check(tb.dut.rootp->aes256_axi__DOT__din_regs[0] == 0u, "3.3c DIN0 stays 0 in FAULT_ALERT");
    std::cout << "  [DONE] Test 3.4 (ST_RETRY & FAULT_ALERT) & Test 3.2/3.3 (FAULT_ALERT)\n";
#else
    std::cout << "  [N/A]  Test 3.4 ST_RETRY/FAULT_ALERT (CFG_MODE=0 baseline has no fault detection)\n";
#endif

    // --- Test 3.6: 1-Cycle Synchronous SW_ZEROIZE & Clean Recovery ---
    tb.reset();
    tb.load_key_din(C3_KEY, C3_PT);
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.6 pre-zeroize C3");
    tb.wait_done();
    // Write SW_ZEROIZE from DONE
    check(tb.wr(REG_CTRL, CTRL_SW_ZERO | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.6 issue SW_ZEROIZE");
    // Wait until sw_zeroize_pulse_q fires and verify 1 cycle later all secret/parity FFs are 0
    tb.tick();
    tb.check_all_secret_ffs_zero("3.6 SW_ZEROIZE from DONE (1-cycle)");
    st = tb.rd(REG_STATUS);
    check((st & STAT_ZEROIZED) != 0, "3.6 ZEROIZED==1 after SW_ZEROIZE");
    check((st & STAT_ALERT) == 0, "3.6 FAULT_ALERT==0 after SW_ZEROIZE");
    check((st & STAT_DONE) == 0, "3.6 DONE==0 after SW_ZEROIZE");
    for (int i = 0; i < 4; ++i) check(tb.rd(REG_DOUT0 + 4u * i) == 0u, "3.6 DOUT==0 after SW_ZEROIZE");

    // Simultaneous SW_ZEROIZE + START while BUSY -> SW_ZEROIZE wins
    tb.load_key_din(C3_KEY, C3_PT);
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.6b start before SW_ZEROIZE");
    check(tb.wr(REG_CTRL, CTRL_SW_ZERO | CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.6b SW_ZEROIZE+START");
    tb.tick();
    tb.check_all_secret_ffs_zero("3.6b SW_ZEROIZE+START priority (1-cycle)");
    st = tb.rd(REG_STATUS);
    check((st & STAT_ZEROIZED) != 0 && (st & STAT_ALERT) == 0 && (st & STAT_BUSY) == 0, "3.6b ZEROIZED=1, ALERT=0, BUSY=0");

    // Reload NEW key (ALT_KEY=all-0xFF, ALT_PT=all-0x00) and encrypt cleanly
    tb.load_key_din(ALT_KEY, ALT_PT);
    check(tb.wr(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN) == RESP_OKAY, "3.6c start ALT vector after SW_ZEROIZE");
    st = tb.wait_done();
    check((st & STAT_DONE) != 0 && (st & STAT_ZEROIZED) == 0 && (st & STAT_ALERT) == 0, "3.6c clean recovery DONE");
    for (int i = 0; i < 4; ++i) {
        uint8_t rr = 0;
        check(tb.rd(REG_DOUT0 + 4u * i, &rr) == ALT_CT[i], "3.6c ALT vector CT matches cryptography golden");
    }
    std::cout << "  [DONE] Test 3.6 1-cycle SW_ZEROIZE & clean recovery\n";

    std::cout << "GATE3_AES256_SUMMARY cfg_mode=" << TEST_CFG_MODE
              << " fi_demo=" << TEST_ENABLE_FI_DEMO
              << " checks=" << g_checks << " fails=" << g_fails << "\n";
    if (g_fails == 0) {
        std::cout << "TB_RESULT: GATE3_AES256_PASS\n";
        return 0;
    }
    std::cout << "TB_RESULT: GATE3_AES256_FAIL\n";
    return 1;
}
