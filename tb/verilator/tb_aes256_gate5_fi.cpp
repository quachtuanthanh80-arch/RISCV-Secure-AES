// File: tb/verilator/tb_aes256_gate5_fi.cpp
// Gate 5 Hybrid Fault Injection & Latent Self-Test campaign for aes256_axi (CFG_MODE=0/1/2).

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include "Vaes256_axi.h"
#include "Vaes256_axi___024root.h"
#include "verilated.h"

#ifndef TEST_CFG_MODE
#define TEST_CFG_MODE 1
#endif

static constexpr uint32_t DEFAULT_SEED = 20260405u;
static constexpr int HANG_CYCLE_LIMIT = 50;
static constexpr int MIN_EFF_ZERO_SDC = 300;
static constexpr double WILSON_Z95 = 1.959963984540054;
static constexpr double MAX_CI_LIMIT = 0.01;
static constexpr int MAX_RAW_TRIALS_PER_CELL = 50000;

static constexpr uint32_t AES_BASE     = 0x80000000u;
static constexpr uint32_t REG_KEY0     = AES_BASE + 0x00u;
static constexpr uint32_t REG_DIN0     = AES_BASE + 0x20u;
static constexpr uint32_t REG_DOUT0    = AES_BASE + 0x30u;
static constexpr uint32_t REG_CTRL     = AES_BASE + 0x40u;
static constexpr uint32_t REG_STATUS   = AES_BASE + 0x44u;

static constexpr uint32_t CTRL_START     = (1u << 0);
static constexpr uint32_t CTRL_SELF_TEST = (1u << 1);
static constexpr uint32_t CTRL_SW_ZERO   = (1u << 2);
static constexpr uint32_t CTRL_IRQ_EN    = (1u << 3);
static constexpr uint32_t CTRL_RETRY_EN  = (1u << 4);

static constexpr uint32_t STAT_BUSY      = (1u << 0);
static constexpr uint32_t STAT_DONE      = (1u << 1);
static constexpr uint32_t STAT_RETRY     = (1u << 2);
static constexpr uint32_t STAT_ALERT     = (1u << 3);
static constexpr uint32_t STAT_ST_PASS   = (1u << 4);
static constexpr uint32_t STAT_ST_FAIL   = (1u << 5);
static constexpr uint32_t STAT_ZEROIZED  = (1u << 6);

struct Vec {
    uint32_t key[8];
    uint32_t pt[4];
    uint32_t ct[4];
};

static std::vector<Vec> load_vectors(const std::string& path) {
    std::vector<Vec> out;
    std::ifstream ifs(path);
    if (!ifs) {
        std::cerr << "ERROR: cannot open " << path << "\n";
        std::exit(2);
    }
    std::string line;
    while (std::getline(ifs, line)) {
        if (line.empty()) continue;
        std::istringstream iss(line);
        std::string tag, khex, phex, chex;
        int reload = 0;
        if (!(iss >> tag >> reload >> khex >> phex >> chex)) continue;
        if (tag == "FIPS197_C3" || tag.rfind("RANDOM_ECB_", 0) == 0) {
            Vec v{};
            for (int i = 0; i < 8; ++i) v.key[i] = static_cast<uint32_t>(std::stoul(khex.substr(i * 8, 8), nullptr, 16));
            for (int i = 0; i < 4; ++i) v.pt[i]  = static_cast<uint32_t>(std::stoul(phex.substr(i * 8, 8), nullptr, 16));
            for (int i = 0; i < 4; ++i) v.ct[i]  = static_cast<uint32_t>(std::stoul(chex.substr(i * 8, 8), nullptr, 16));
            out.push_back(v);
        }
    }
    return out;
}

template <size_t N>
static void clear_wdata(VlWide<N>& dst) {
    for (size_t i = 0; i < N; ++i) dst[i] = 0u;
}

template <size_t N>
static void set_bit_wdata(VlWide<N>& dst, int bit) {
    dst[bit / 32] |= (1u << (bit % 32));
}

template <size_t N>
static bool get_bit_wdata(const VlWide<N>& src, int bit) {
    return ((src[bit / 32] >> (bit % 32)) & 1u) != 0u;
}

struct CellStats {
    int total = 0;
    int no_op = 0;
    int recovered = 0;
    int zeroized_alerted = 0;
    int sdc = 0;
    int masked_benign = 0;
    int hang = 0;
    int intra_mbu_total = 0;
    int intra_mbu_sdc = 0;
    int inter_mbu_total = 0;
    int inter_mbu_sdc = 0;
};

struct CiResult {
    double lo = 0.0;
    double hi = 1.0;
    double half_width = 1.0;
    std::string method;
    bool met = false;
};

static CiResult compute_sdc_ci(int sdc, int n) {
    CiResult r;
    if (n <= 0) {
        r.method = "insufficient";
        r.met = false;
        return r;
    }
    if (sdc == 0) {
        r.lo = 0.0;
        r.hi = std::min(1.0, 3.0 / static_cast<double>(n));
        r.half_width = r.hi;
        r.method = "rule_of_three_95";
        r.met = (n >= MIN_EFF_ZERO_SDC) && ((3.0 / static_cast<double>(n)) <= (MAX_CI_LIMIT + 1e-12));
        return r;
    }
    double dn = static_cast<double>(n);
    double p = static_cast<double>(sdc) / dn;
    double z2 = WILSON_Z95 * WILSON_Z95;
    double denom = 1.0 + z2 / dn;
    double center = (p + z2 / (2.0 * dn)) / denom;
    double hw = (WILSON_Z95 / denom) * std::sqrt((p * (1.0 - p)) / dn + z2 / (4.0 * dn * dn));
    r.lo = std::max(0.0, center - hw);
    r.hi = std::min(1.0, center + hw);
    r.half_width = hw;
    r.method = "wilson_95";
    r.met = (n >= MIN_EFF_ZERO_SDC) && (hw <= (MAX_CI_LIMIT + 1e-12));
    return r;
}

struct LatentResult {
    std::string group;
    std::string name;
    std::string model;
    std::string outcome; // "st_detected", "safe_immediate_alert", "latent_undetected"
};

class FiHarness {
public:
    Vaes256_axi dut;

    FiHarness() {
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
        clear_all_fi();
        dut.eval();
    }

    void clear_all_fi() {
        auto* rp = dut.rootp;
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_xor);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_sa0);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_sa1);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_xor);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_sa0);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_sa1);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_xor);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_sa0);
        clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_sa1);
        rp->aes256_axi__DOT__fi_axi_dout_par_sa0 = 0;
        rp->aes256_axi__DOT__fi_axi_dout_par_sa1 = 0;
#if TEST_CFG_MODE == 1
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_state_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_state_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_ks_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_ks_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_din_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_din_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_key_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_key_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_dout_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_dout_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_parity_fault_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_parity_fault_sa1 = 0;
#endif
#if TEST_CFG_MODE == 2
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_state_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_state_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_ks_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_ks_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_dout_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_dout_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_fault_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_fault_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_even_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_even_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_odd_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_odd_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_even_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_even_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_odd_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_odd_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_in_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_in_sa1 = 0;
#endif
#if TEST_CFG_MODE != 0
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_xor_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_xor_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_xor_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_xor_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_state_err_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_state_err_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_err_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_err_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_inj_match_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_inj_match_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_inj_match_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_inj_match_sa1 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_fault_sa0 = 0;
        rp->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_fault_sa1 = 0;
#endif
    }

    void tick() {
        dut.aclk = 0;
        dut.eval();
        dut.aclk = 1;
        dut.eval();
    }

    void reset(int n = 4) {
        clear_all_fi();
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

    void axi_write(uint32_t addr, uint32_t data) {
        dut.s_axi_awaddr = addr;
        dut.s_axi_awvalid = 1;
        dut.s_axi_wdata = data;
        dut.s_axi_wstrb = 0xF;
        dut.s_axi_wvalid = 1;
        dut.s_axi_bready = 1;
        bool aw = false, w = false;
        while (!(aw && w)) {
            if (!aw && dut.s_axi_awready) aw = true;
            if (!w  && dut.s_axi_wready)  w  = true;
            tick();
            if (aw) dut.s_axi_awvalid = 0;
            if (w)  dut.s_axi_wvalid = 0;
        }
        while (!dut.s_axi_bvalid) tick();
        tick();
        dut.s_axi_bready = 0;
    }

    uint32_t axi_read(uint32_t addr) {
        dut.s_axi_araddr = addr;
        dut.s_axi_arvalid = 1;
        dut.s_axi_rready = 1;
        while (!dut.s_axi_arready) tick();
        tick();
        dut.s_axi_arvalid = 0;
        while (!dut.s_axi_rvalid) tick();
        uint32_t v = dut.s_axi_rdata;
        tick();
        dut.s_axi_rready = 0;
        return v;
    }

    void load_vec(const Vec& v) {
        for (int i = 0; i < 8; ++i) axi_write(REG_KEY0 + 4u * i, v.key[i]);
        for (int i = 0; i < 4; ++i) axi_write(REG_DIN0 + 4u * i, v.pt[i]);
    }

    bool all_secret_ffs_zero() {
        auto* rp = dut.rootp;
        for (int i = 0; i < 8; ++i) {
            if (rp->aes256_axi__DOT__key_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__key_parity_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__key_parity_odd_regs[i] != 0) return false;
        }
        for (int i = 0; i < 4; ++i) {
            if (rp->aes256_axi__DOT__din_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__din_parity_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__din_parity_odd_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__dout_regs[i] != 0) return false;
            if (rp->aes256_axi__DOT__dout_parity_regs[i] != 0) return false;
        }
        for (int w = 0; w < 4; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[w] != 0) return false;
            if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[w] != 0) return false;
        }
        for (int w = 0; w < 8; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[w] != 0) return false;
        }
        if (rp->aes256_axi__DOT__u_aes_core__DOT__state_p_reg != 0) return false;
        if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_p_reg != 0) return false;
        if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_p_reg != 0) return false;
#if TEST_CFG_MODE == 2
        for (int w = 0; w < 4; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__state_b_reg[w] != 0) return false;
            if (rp->aes256_axi__DOT__u_aes_core__DOT__dout_b_reg[w] != 0) return false;
        }
        for (int w = 0; w < 8; ++w) {
            if (rp->aes256_axi__DOT__u_aes_core__DOT__ks_b_reg[w] != 0) return false;
        }
#endif
        return true;
    }

    // Direct fast pulse for START (avoiding AXI delay hiding round 1)
    void pulse_start_direct(bool retry_en = true, bool key_reloaded = true) {
        auto* rp = dut.rootp;
        rp->aes256_axi__DOT__retry_en_q = retry_en ? 1 : 0;
        rp->aes256_axi__DOT__irq_en_q = 1;
        rp->aes256_axi__DOT__start_pulse_q = 1;
        rp->aes256_axi__DOT__key_reloaded_q = key_reloaded ? 1 : 0;
        rp->aes256_axi__DOT__dout_valid_buf_q = 0;
        tick();
        rp->aes256_axi__DOT__start_pulse_q = 0;
        rp->aes256_axi__DOT__key_reloaded_q = 0;
    }

    // Read DOUT directly as AXI read mux sees it (for cycle-accurate retry gating check)
    bool dout_is_zero_raw() {
        auto* rp = dut.rootp;
        uint32_t d0 = axi_read(REG_DOUT0);
        uint32_t d1 = axi_read(REG_DOUT0 + 4u);
        uint32_t d2 = axi_read(REG_DOUT0 + 8u);
        uint32_t d3 = axi_read(REG_DOUT0 + 12u);
        (void)rp;
        return (d0 == 0u && d1 == 0u && d2 == 0u && d3 == 0u);
    }

    void read_dout(uint32_t out[4]) {
        for (int i = 0; i < 4; ++i) out[i] = axi_read(REG_DOUT0 + 4u * i);
    }
};

enum class Submod { SBOX, MIXCOL, KEYSCHED, STATE_REG, KS_REG, KEY_REGS, DIN_REGS, DOUT_REG, FSM_STATE, ROUND_CNT };
enum class FModel { SEU, SA01, MBU2 };

static const char* submod_name(Submod s) {
    switch (s) {
        case Submod::SBOX:      return "sbox";
        case Submod::MIXCOL:    return "mixcolumns";
        case Submod::KEYSCHED:  return "keysched";
        case Submod::STATE_REG: return "state_reg";
        case Submod::KS_REG:    return "ks_reg";
        case Submod::KEY_REGS:  return "key_regs";
        case Submod::DIN_REGS:  return "din_regs";
        case Submod::DOUT_REG:  return "dout_reg";
        case Submod::FSM_STATE: return "fsm_state";
        case Submod::ROUND_CNT: return "round_cnt";
    }
    return "unknown";
}

static const char* fmodel_name(FModel m) {
    switch (m) {
        case FModel::SEU:  return "SEU";
        case FModel::SA01: return "SA0_SA1";
        case FModel::MBU2: return "MBU_2BIT";
    }
    return "unknown";
}

static int submod_width(Submod s) {
    switch (s) {
        case Submod::SBOX:      return 128;
        case Submod::MIXCOL:    return 128;
        case Submod::KEYSCHED:  return 256;
        case Submod::STATE_REG: return 128;
        case Submod::KS_REG:    return 256;
        case Submod::KEY_REGS:  return 256;
        case Submod::DIN_REGS:  return 128;
        case Submod::DOUT_REG:  return 128;
        case Submod::FSM_STATE: return 4;
        case Submod::ROUND_CNT: return 4;
    }
    return 0;
}

static void run_trial(FiHarness& tb, const Vec& v, Submod sm, FModel fm, std::mt19937& rng,
                      CellStats& st, uint32_t seed, std::ofstream& csv_ofs) {
    st.total++;
    tb.reset(3);
    tb.load_vec(v);

    auto* rp = tb.dut.rootp;
    int width = submod_width(sm);
    int b0 = std::uniform_int_distribution<int>(0, (fm == FModel::MBU2) ? (width - 2) : (width - 1))(rng);
    int sa_val = std::uniform_int_distribution<int>(0, 1)(rng); // 0=SA0, 1=SA1
    int target_round = std::uniform_int_distribution<int>(1, 13)(rng);

    bool is_intra_mbu = (fm == FModel::MBU2) && ((b0 / 8) == ((b0 + 1) / 8));

    auto apply_sa_regs = [&](Submod target) {
        if (target == Submod::KEY_REGS) {
            int wi = 7 - (b0 / 32), bi = b0 % 32;
            if (sa_val == 0) rp->aes256_axi__DOT__key_regs[wi] &= ~(1u << bi);
            else             rp->aes256_axi__DOT__key_regs[wi] |=  (1u << bi);
        } else if (target == Submod::DIN_REGS) {
            int wi = 3 - (b0 / 32), bi = b0 % 32;
            if (sa_val == 0) rp->aes256_axi__DOT__din_regs[wi] &= ~(1u << bi);
            else             rp->aes256_axi__DOT__din_regs[wi] |=  (1u << bi);
        } else if (target == Submod::STATE_REG) {
            int wi = b0 / 32, bi = b0 % 32;
            if (sa_val == 0) rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[wi] &= ~(1u << bi);
            else             rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[wi] |=  (1u << bi);
        } else if (target == Submod::KS_REG) {
            int wi = b0 / 32, bi = b0 % 32;
            if (sa_val == 0) rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[wi] &= ~(1u << bi);
            else             rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[wi] |=  (1u << bi);
        } else if (target == Submod::DOUT_REG) {
            int wi = b0 / 32, bi = b0 % 32;
            if (sa_val == 0) rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[wi] &= ~(1u << bi);
            else             rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[wi] |=  (1u << bi);
        } else if (target == Submod::FSM_STATE) {
            if (sa_val == 0) rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q &= ~(1u << b0);
            else             rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q |=  (1u << b0);
        } else if (target == Submod::ROUND_CNT) {
            if (sa_val == 0) rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q &= ~(1u << b0);
            else             rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q |=  (1u << b0);
        }
    };

    auto flip_bit_reg = [&](Submod target, int b) {
        if (target == Submod::KEY_REGS) {
            int wi = 7 - (b / 32), bi = b % 32;
            rp->aes256_axi__DOT__key_regs[wi] ^= (1u << bi);
        } else if (target == Submod::DIN_REGS) {
            int wi = 3 - (b / 32), bi = b % 32;
            rp->aes256_axi__DOT__din_regs[wi] ^= (1u << bi);
        } else if (target == Submod::STATE_REG) {
            rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[b / 32] ^= (1u << (b % 32));
        } else if (target == Submod::KS_REG) {
            rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[b / 32] ^= (1u << (b % 32));
        } else if (target == Submod::DOUT_REG) {
            rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[b / 32] ^= (1u << (b % 32));
        } else if (target == Submod::FSM_STATE) {
            rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q ^= (1u << b);
        } else if (target == Submod::ROUND_CNT) {
            rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q ^= (1u << b);
        }
    };

    bool fault_mutated_value = false;
    bool retry_seen = false;
    bool retry_dout_was_zero = true;
    bool alert_seen = false;
    bool injected = false;
    bool finished = false;
    int inj_cycle = -1;

    // Pre-START fault injection for KEY_REGS / DIN_REGS
    if (sm == Submod::KEY_REGS || sm == Submod::DIN_REGS) {
        if (fm == FModel::SEU) {
            flip_bit_reg(sm, b0);
            fault_mutated_value = true;
        } else if (fm == FModel::MBU2) {
            flip_bit_reg(sm, b0);
            flip_bit_reg(sm, b0 + 1);
            fault_mutated_value = true;
        } else {
            uint32_t old_w = (sm == Submod::KEY_REGS) ? rp->aes256_axi__DOT__key_regs[7 - (b0 / 32)]
                                                      : rp->aes256_axi__DOT__din_regs[3 - (b0 / 32)];
            apply_sa_regs(sm);
            uint32_t new_w = (sm == Submod::KEY_REGS) ? rp->aes256_axi__DOT__key_regs[7 - (b0 / 32)]
                                                      : rp->aes256_axi__DOT__din_regs[3 - (b0 / 32)];
            fault_mutated_value = (old_w != new_w);
        }
        inj_cycle = 0;
        injected = true;
        tb.dut.eval();
    }

    // Persistent SA0/SA1 on combinational submodule outputs held across all rounds
    if ((sm == Submod::SBOX || sm == Submod::MIXCOL || sm == Submod::KEYSCHED) && fm == FModel::SA01) {
        if (sm == Submod::SBOX) {
            if (sa_val == 0) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_sa0, b0);
            else             set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_sa1, b0);
        } else if (sm == Submod::MIXCOL) {
            if (sa_val == 0) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_sa0, b0);
            else             set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_sa1, b0);
        } else {
            if (sa_val == 0) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_sa0, b0);
            else             set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_sa1, b0);
        }
        injected = true;
    }

    tb.pulse_start_direct(true);

    // Cycle through encryption and inject at target round/state
    for (int cyc = 0; cyc < HANG_CYCLE_LIMIT; ++cyc) {
        uint8_t st_fsm = rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q;
        uint8_t rcnt   = rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q;

        // Track if persistent combinational SA0/SA1 ever altered the wire
        if (fm == FModel::SA01 && (st_fsm == 2 || st_fsm == 3)) {
            if (sm == Submod::SBOX && st_fsm == 2) {
                bool raw_b = get_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__sb_out, b0);
                if (raw_b != (sa_val != 0)) {
                    if (!fault_mutated_value) inj_cycle = cyc;
                    fault_mutated_value = true;
                }
            } else if (sm == Submod::MIXCOL && st_fsm == 2) {
                bool raw_b = get_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__mc_out, b0);
                if (raw_b != (sa_val != 0)) {
                    if (!fault_mutated_value) inj_cycle = cyc;
                    fault_mutated_value = true;
                }
            } else if (sm == Submod::KEYSCHED && st_fsm == 2) {
                bool raw_b = get_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__ks_next, b0);
                if (raw_b != (sa_val != 0)) {
                    if (!fault_mutated_value) inj_cycle = cyc;
                    fault_mutated_value = true;
                }
            }
        }

        // For persistent SA0/SA1 on KEY_REGS/DIN_REGS, keep fault stuck during ST_INIT/RETRY
        if (injected && fm == FModel::SA01 && (sm == Submod::KEY_REGS || sm == Submod::DIN_REGS)) {
            apply_sa_regs(sm);
        }

        // Transient or SA0/SA1 injection at target round
        if (!injected) {
            bool hit = false;
            if (sm == Submod::DOUT_REG) hit = (st_fsm == 4); // ST_DONE
            else hit = (st_fsm == 2 && rcnt == target_round); // ST_ROUND

            if (hit) {
                inj_cycle = cyc;
                if (sm == Submod::SBOX || sm == Submod::MIXCOL || sm == Submod::KEYSCHED) {
                    if (sm == Submod::SBOX) {
                        set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_xor, b0);
                        if (fm == FModel::MBU2) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_xor, b0 + 1);
                    } else if (sm == Submod::MIXCOL) {
                        set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_xor, b0);
                        if (fm == FModel::MBU2) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_xor, b0 + 1);
                    } else {
                        set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_xor, b0);
                        if (fm == FModel::MBU2) set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_xor, b0 + 1);
                    }
                    fault_mutated_value = true;
                    tb.dut.eval();
                    tb.tick();
                    clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_xor);
                    clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_mc_xor);
                    clear_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_ks_xor);
                    injected = true;
                    continue;
                } else {
                    if (fm == FModel::SEU) {
                        flip_bit_reg(sm, b0);
                        fault_mutated_value = true;
                    } else if (fm == FModel::MBU2) {
                        flip_bit_reg(sm, b0);
                        flip_bit_reg(sm, b0 + 1);
                        fault_mutated_value = true;
                    } else {
                        uint32_t old_v = 0, new_v = 0;
                        if (sm == Submod::STATE_REG) old_v = rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[b0 / 32];
                        else if (sm == Submod::KS_REG) old_v = rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[b0 / 32];
                        else if (sm == Submod::DOUT_REG) old_v = rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[b0 / 32];
                        else if (sm == Submod::FSM_STATE) old_v = rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q;
                        else if (sm == Submod::ROUND_CNT) old_v = rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q;
                        apply_sa_regs(sm);
                        if (sm == Submod::STATE_REG) new_v = rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[b0 / 32];
                        else if (sm == Submod::KS_REG) new_v = rp->aes256_axi__DOT__u_aes_core__DOT__ks_reg[b0 / 32];
                        else if (sm == Submod::DOUT_REG) new_v = rp->aes256_axi__DOT__u_aes_core__DOT__dout_reg[b0 / 32];
                        else if (sm == Submod::FSM_STATE) new_v = rp->aes256_axi__DOT__u_aes_core__DOT__fsm_state_q;
                        else if (sm == Submod::ROUND_CNT) new_v = rp->aes256_axi__DOT__u_aes_core__DOT__round_cnt_q;
                        fault_mutated_value = (old_v != new_v);
                    }
                    injected = true;
                    tb.dut.eval();
                }
            }
        } else if (fm == FModel::SA01 && (sm == Submod::STATE_REG || sm == Submod::KS_REG ||
                   sm == Submod::DOUT_REG || sm == Submod::FSM_STATE || sm == Submod::ROUND_CNT)) {
            if (st_fsm == 2 || st_fsm == 3 || st_fsm == 4) {
                apply_sa_regs(sm);
                tb.dut.eval();
            }
        }

        tb.tick();

        if (rp->aes256_axi__DOT__core_retry_active) {
            retry_seen = true;
            // Verify DOUT mux is masked to 0 throughout retry
            bool all_zero_out = (rp->aes256_axi__DOT__dout_readable == 0);
            if (!all_zero_out) retry_dout_was_zero = false;
        }
        if (rp->aes256_axi__DOT__core_fault_alert) {
            alert_seen = true;
            finished = true;
            break;
        }
        if (rp->aes256_axi__DOT__core_done && !rp->aes256_axi__DOT__core_busy) {
            finished = true;
            break;
        }
    }

    if (!fault_mutated_value) {
        st.no_op++;
        tb.clear_all_fi();
        return;
    }

    if (fm == FModel::MBU2) {
        if (is_intra_mbu) st.intra_mbu_total++;
        else st.inter_mbu_total++;
    }

    uint32_t got[4];
    tb.read_dout(got);
    uint32_t status = tb.axi_read(REG_STATUS);
    bool ct_ok = (got[0] == v.ct[0] && got[1] == v.ct[1] && got[2] == v.ct[2] && got[3] == v.ct[3]);
    bool dout_zero = (got[0] == 0u && got[1] == 0u && got[2] == 0u && got[3] == 0u);
    bool ffs_zero = tb.all_secret_ffs_zero();
    int irq_val = static_cast<int>(tb.dut.irq);

    tb.clear_all_fi();

    const char* outcome = "SDC";
    if (!finished) {
        st.hang++;
        outcome = "HANG";
    } else if (alert_seen || (status & STAT_ALERT)) {
        if (dout_zero && (status & STAT_ZEROIZED) && irq_val == 1 && ffs_zero) {
            st.zeroized_alerted++;
            outcome = "DETECTED_ZEROIZED";
        } else {
            st.sdc++;
            outcome = "SDC";
            if (fm == FModel::MBU2) { if (is_intra_mbu) st.intra_mbu_sdc++; else st.inter_mbu_sdc++; }
        }
    } else if (retry_seen || (status & STAT_RETRY)) {
        if (ct_ok && retry_dout_was_zero) {
            st.recovered++;
            outcome = "DETECTED_RECOVERED";
        } else {
            st.sdc++;
            outcome = "SDC";
            if (fm == FModel::MBU2) { if (is_intra_mbu) st.intra_mbu_sdc++; else st.inter_mbu_sdc++; }
        }
    } else if (ct_ok) {
        st.masked_benign++;
        outcome = "MASKED";
    } else {
        st.sdc++;
        outcome = "SDC";
        if (fm == FModel::MBU2) { if (is_intra_mbu) st.intra_mbu_sdc++; else st.inter_mbu_sdc++; }
    }

    if (csv_ofs.is_open()) {
        const char* csv_model = (fm == FModel::SA01) ? (sa_val == 0 ? "SA0" : "SA1") : fmodel_name(fm);
        int retry_col = (retry_seen || ((status & STAT_RETRY) != 0u)) ? 1 : 0;
        int alert_col = (alert_seen || ((status & STAT_ALERT) != 0u)) ? 1 : 0;
        int zero_col  = (((status & STAT_ZEROIZED) != 0u) && ffs_zero) ? 1 : 0;
        int match_col = ct_ok ? 1 : 0;
        csv_ofs << seed << "," << TEST_CFG_MODE << "," << csv_model << "," << submod_name(sm)
                << "," << b0 << "," << inj_cycle << "," << outcome << "," << retry_col
                << "," << alert_col << "," << zero_col << "," << irq_val << "," << match_col << "\n";
    }
}

static bool test_hybrid_policy(FiHarness& tb, const Vec& v) {
#if TEST_CFG_MODE == 0
    (void)tb; (void)v;
    return true;
#else
    auto* rp = tb.dut.rootp;
    bool ok = true;

    // Branch 1: Transient 1-bit SEU with RETRY_EN=1 -> 1-block retry recovery, DOUT==0 during retry
    tb.reset(4);
    tb.load_vec(v);
    tb.pulse_start_direct(true);
    for (int i = 0; i < 6; ++i) tb.tick(); // In ST_ROUND
    rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[0] ^= 0x1u;
    tb.dut.eval();
    tb.tick();
    bool saw_retry = (rp->aes256_axi__DOT__core_retry_active == 1);
    bool dout_masked = tb.dout_is_zero_raw();
    while (rp->aes256_axi__DOT__core_busy) tb.tick();
    uint32_t st1 = tb.axi_read(REG_STATUS);
    uint32_t ct1[4];
    tb.read_dout(ct1);
    bool b1_ok = saw_retry && dout_masked && ((st1 & STAT_RETRY) != 0) && ((st1 & STAT_ALERT) == 0) &&
                 (ct1[0] == v.ct[0] && ct1[1] == v.ct[1] && ct1[2] == v.ct[2] && ct1[3] == v.ct[3]);
    std::cout << "  HYBRID_BRANCH1_TRANSIENT_SEU: " << (b1_ok ? "PASS" : "FAIL")
              << " saw_retry=" << saw_retry << " dout_masked=" << dout_masked
              << " status=0x" << std::hex << st1 << std::dec << "\n";
    ok &= b1_ok;

    // Branch 2a: Repeated SEU under same key -> 1-cycle zeroize, sticky FAULT_ALERT, irq==1, 0% SDC
    tb.pulse_start_direct(true, false);
    for (int i = 0; i < 6; ++i) tb.tick();
    rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[0] ^= 0x1u;
    tb.dut.eval();
    tb.tick();
    bool z2a = tb.all_secret_ffs_zero();
    uint32_t st2a = tb.axi_read(REG_STATUS);
    uint32_t ct2a[4];
    tb.read_dout(ct2a);
    bool b2a_ok = z2a && ((st2a & STAT_ALERT) != 0) && ((st2a & STAT_ZEROIZED) != 0) &&
                  (tb.dut.irq == 1) && (ct2a[0] == 0 && ct2a[1] == 0 && ct2a[2] == 0 && ct2a[3] == 0);
    std::cout << "  HYBRID_BRANCH2A_REPEATED_SEU: " << (b2a_ok ? "PASS" : "FAIL")
              << " zeroized_1cyc=" << z2a << " irq=" << (int)tb.dut.irq
              << " status=0x" << std::hex << st2a << std::dec << "\n";
    ok &= b2a_ok;

    // Branch 2b: Persistent SA1 with RETRY_EN=1 -> escalates on retry, zeroized, 0% SDC
    tb.reset(4);
    tb.load_vec(v);
    set_bit_wdata(rp->aes256_axi__DOT__u_aes_core__DOT__fi_sbox_sa1, 0);
    tb.pulse_start_direct(true);
    for (int i = 0; i < 40; ++i) {
        tb.tick();
        if (rp->aes256_axi__DOT__core_fault_alert) break;
    }
    bool z2b = tb.all_secret_ffs_zero();
    uint32_t st2b = tb.axi_read(REG_STATUS);
    uint32_t ct2b[4];
    tb.read_dout(ct2b);
    tb.clear_all_fi();
    bool b2b_ok = z2b && ((st2b & STAT_ALERT) != 0) && (tb.dut.irq == 1) &&
                  (ct2b[0] == 0 && ct2b[1] == 0 && ct2b[2] == 0 && ct2b[3] == 0);
    std::cout << "  HYBRID_BRANCH2B_PERSISTENT_SA1: " << (b2b_ok ? "PASS" : "FAIL")
              << " zeroized_1cyc=" << z2b << " irq=" << (int)tb.dut.irq
              << " status=0x" << std::hex << st2b << std::dec << "\n";
    ok &= b2b_ok;

    // Branch 2c: Fault with RETRY_EN=0 -> immediate 1-cycle zeroize without retry
    tb.reset(4);
    tb.load_vec(v);
    tb.pulse_start_direct(false);
    for (int i = 0; i < 5; ++i) tb.tick();
    rp->aes256_axi__DOT__u_aes_core__DOT__state_reg[0] ^= 0x1u;
    tb.dut.eval();
    tb.tick();
    bool z2c = tb.all_secret_ffs_zero();
    uint32_t st2c = tb.axi_read(REG_STATUS);
    bool b2c_ok = z2c && ((st2c & STAT_ALERT) != 0) && ((st2c & STAT_RETRY) == 0) && (tb.dut.irq == 1);
    std::cout << "  HYBRID_BRANCH2C_NO_RETRY_ZEROIZE: " << (b2c_ok ? "PASS" : "FAIL")
              << " zeroized_1cyc=" << z2c << " irq=" << (int)tb.dut.irq
              << " status=0x" << std::hex << st2c << std::dec << "\n";
    ok &= b2c_ok;

    return ok;
#endif
}

static std::vector<LatentResult> run_latent_selftest(FiHarness& tb, const Vec& v) {
    std::vector<LatentResult> res;
#if TEST_CFG_MODE == 0
    (void)tb; (void)v;
    return res;
#else
    auto test_one = [&](const std::string& grp, const std::string& nm, int sa, auto set_fn) {
        tb.reset(4);
        tb.load_vec(v);
        set_fn(tb.dut.rootp, sa);
        tb.dut.eval();

        // Check if SA1 causes an immediate Fail-Safe alert on a normal encryption start
        tb.axi_write(REG_CTRL, CTRL_SELF_TEST | CTRL_IRQ_EN | CTRL_RETRY_EN);
        uint32_t st = 0;
        for (int p = 0; p < 20; ++p) {
            st = tb.axi_read(REG_STATUS);
            if (!(st & STAT_BUSY)) break;
        }
        std::string outcome;
        if ((st & STAT_ST_FAIL) && (st & STAT_ALERT) && tb.dut.irq == 1) {
            outcome = "st_detected";
        } else {
            // If SELF_TEST passed, check whether the fault is non-latent (triggers immediate alert in mission mode)
            tb.reset(4);
            tb.load_vec(v);
            set_fn(tb.dut.rootp, sa);
            tb.pulse_start_direct(false);
            bool imm_alert = false;
            for (int c = 0; c < 20; ++c) {
                tb.tick();
                if (tb.dut.rootp->aes256_axi__DOT__core_fault_alert) { imm_alert = true; break; }
            }
            outcome = imm_alert ? "safe_immediate_alert" : "latent_undetected";
        }
        tb.clear_all_fi();
        res.push_back({grp, nm, sa == 0 ? "SA0" : "SA1", outcome});
    };

    auto test_sa01 = [&](const std::string& grp, const std::string& nm, auto set_fn) {
        test_one(grp, nm, 0, set_fn);
        test_one(grp, nm, 1, set_fn);
    };

#if TEST_CFG_MODE == 1
    test_sa01("parity_checker", "par_err_state", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_state_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_state_sa0=1; });
    test_sa01("parity_checker", "par_err_ks",    [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_ks_sa1=1;    else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_ks_sa0=1; });
    test_sa01("parity_checker", "par_err_din",   [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_din_sa1=1;   else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_din_sa0=1; });
    test_sa01("parity_checker", "par_err_key",   [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_key_sa1=1;   else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_key_sa0=1; });
    test_sa01("parity_checker", "par_err_dout",  [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_dout_sa1=1;  else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_par_err_dout_sa0=1; });
    test_sa01("parity_checker", "parity_fault_raw", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_parity_fault_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_parity_chk__DOT__fi_parity_fault_sa0=1; });
#endif
#if TEST_CFG_MODE == 2
    test_sa01("dmr_comparator", "dmr_err_state", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_state_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_state_sa0=1; });
    test_sa01("dmr_comparator", "dmr_err_ks",    [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_ks_sa1=1;    else r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_ks_sa0=1; });
    test_sa01("dmr_comparator", "dmr_err_dout",  [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_dout_sa1=1;  else r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_err_dout_sa0=1; });
    test_sa01("dmr_comparator", "dmr_fault_raw", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_fault_sa1=1;     else r->aes256_axi__DOT__u_aes_core__DOT__gen_dmr_core__DOT__fi_dmr_fault_sa0=1; });
    test_sa01("input_parity", "par_err_din_even", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_even_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_even_sa0=1; });
    test_sa01("input_parity", "par_err_din_odd", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_odd_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_din_odd_sa0=1; });
    test_sa01("input_parity", "par_err_key_even", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_even_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_even_sa0=1; });
    test_sa01("input_parity", "par_err_key_odd", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_odd_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_key_odd_sa0=1; });
    test_sa01("input_parity", "par_err_in", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_in_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_in_parity_chk__DOT__fi_par_err_in_sa0=1; });
#endif
    test_sa01("axi_dout_checker", "axi_dout_par_err", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__fi_axi_dout_par_sa1=1; else r->aes256_axi__DOT__fi_axi_dout_par_sa0=1; });
    test_sa01("dual_rail_fsm", "fsm_state_err_raw", [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_state_err_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_state_err_sa0=1; });
    test_sa01("dual_rail_fsm", "fsm_inj_match",     [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_inj_match_sa1=1; else r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_inj_match_sa0=1; });
    test_sa01("dual_rail_fsm", "fsm_fault_raw",     [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_fault_sa1=1;     else r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_fault_sa0=1; });
    test_sa01("dual_rail_rcnt", "rcnt_err_raw",     [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_err_sa1=1;      else r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_err_sa0=1; });
    test_sa01("dual_rail_rcnt", "rcnt_inj_match",   [](auto* r, int sa){ if(sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_inj_match_sa1=1;else r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_inj_match_sa0=1; });
    for (int b = 0; b < 4; ++b) {
        test_sa01("dual_rail_fsm", "fsm_xor_bit" + std::to_string(b), [b](auto* r, int sa){
            if (sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_xor_sa1 |= (1u << b);
            else    r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_fsm_xor_sa0 |= (1u << b);
        });
        test_sa01("dual_rail_rcnt", "rcnt_xor_bit" + std::to_string(b), [b](auto* r, int sa){
            if (sa) r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_xor_sa1 |= (1u << b);
            else    r->aes256_axi__DOT__u_aes_core__DOT__gen_dr_chk__DOT__fi_rcnt_xor_sa0 |= (1u << b);
        });
    }
    return res;
#endif
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    std::string vec_path = "sim_build/phase3/gate2_vectors.txt";
    std::string json_path = "reports/phase4/gate5_fi_cfg" + std::to_string(TEST_CFG_MODE) + ".json";
    std::string csv_path = "reports/phase4/fi_cfg" + std::to_string(TEST_CFG_MODE) + ".csv";
    uint32_t seed = DEFAULT_SEED;
    int trials_arg = 0; // 0 = auto formula mode

    if (const char* env_trials = std::getenv("GATE5_TRIALS")) {
        if (env_trials[0] != '\0') trials_arg = std::atoi(env_trials);
    }

    int pos_idx = 0;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--vectors" && i + 1 < argc) {
            vec_path = argv[++i];
        } else if (a == "--json" && i + 1 < argc) {
            json_path = argv[++i];
        } else if (a == "--csv" && i + 1 < argc) {
            csv_path = argv[++i];
        } else if (a == "--trials" && i + 1 < argc) {
            trials_arg = std::atoi(argv[++i]);
        } else if (a == "--seed" && i + 1 < argc) {
            seed = static_cast<uint32_t>(std::stoul(argv[++i]));
        } else if (a.rfind("--", 0) == 0) {
            std::cerr << "ERROR: unknown flag " << a << "\n";
            return 2;
        } else {
            if (pos_idx == 0) vec_path = a;
            else if (pos_idx == 1) json_path = a;
            else if (pos_idx == 2) csv_path = a;
            pos_idx++;
        }
    }

    auto vecs = load_vectors(vec_path);
    if (vecs.empty()) {
        std::cerr << "ERROR: no golden vectors loaded\n";
        return 2;
    }

    std::ofstream csv_ofs(csv_path);
    if (!csv_ofs) {
        std::cerr << "ERROR: cannot open CSV output " << csv_path << "\n";
        return 2;
    }
    csv_ofs << "seed,cfg,model,target,bit,cycle,outcome,retry_occurred,fault_alert,zeroized,irq,dout_match\n";

    std::mt19937 rng(seed + static_cast<uint32_t>(TEST_CFG_MODE) * 1000u);
    FiHarness tb;

    const std::string ci_formula =
        "SDC=0: rule_of_three 95% UB=3/n<=1% (n>=300); SDC>0: wilson 95% half-width z*sqrt(p(1-p)/n+z^2/(4n^2))/(1+z^2/n)<=1% (z=1.96)";
    std::cout << "GATE5_START cfg_mode=" << TEST_CFG_MODE
              << " seed=" << seed
              << " trials_mode=" << (trials_arg > 0 ? ("fixed_" + std::to_string(trials_arg)) : "auto_ci95_1pct")
              << " hang_cycle_limit=" << HANG_CYCLE_LIMIT << "\n";
    std::cout << "CI_FORMULA: " << ci_formula << "\n";
    std::cout << "CSV_PATH: " << csv_path << "\n";

    // Part B: Explicit Hybrid Policy tests
    bool hybrid_ok = test_hybrid_policy(tb, vecs[0]);

    // Part A: 10 submodules x 3 fault models
    std::vector<Submod> sms = {
        Submod::SBOX, Submod::MIXCOL, Submod::KEYSCHED,
        Submod::STATE_REG, Submod::KS_REG, Submod::KEY_REGS,
        Submod::DIN_REGS, Submod::DOUT_REG, Submod::FSM_STATE, Submod::ROUND_CNT
    };
    std::vector<FModel> fms = {FModel::SEU, FModel::SA01, FModel::MBU2};

    std::map<std::pair<std::string, std::string>, CellStats> table;
    std::map<std::pair<std::string, std::string>, CiResult> ci_table;
    int single_bit_sdc = 0;
    int single_bit_hang = 0;
    int mbu_sdc = 0;
    bool all_ci_met = true;

    std::cout << "\nSubmodule      | FaultModel |   n (no-op) | Rec | Zero | SDC | Mask | Hang |   SDC% | SDC 95% CI                | DC_SPF\n";
    std::cout << "---------------+------------+-------------+-----+------+-----+------+------+--------+---------------------------+-------\n";

    for (Submod sm : sms) {
        for (FModel fm : fms) {
            CellStats cs;
            CiResult ci;
            int idx = 0;
            while (cs.total < MAX_RAW_TRIALS_PER_CELL) {
                const Vec& v = vecs[idx % vecs.size()];
                run_trial(tb, v, sm, fm, rng, cs, seed, csv_ofs);
                idx++;
                int eff = cs.total - cs.no_op;
                if (trials_arg > 0) {
                    if (eff >= trials_arg) break;
                } else {
                    if (eff >= MIN_EFF_ZERO_SDC) {
                        ci = compute_sdc_ci(cs.sdc, eff);
                        if (ci.met) break;
                    }
                }
            }
            int eff = cs.total - cs.no_op;
            ci = compute_sdc_ci(cs.sdc, eff);
            if (trials_arg == 0 && !ci.met) all_ci_met = false;
            int dangerous = cs.recovered + cs.zeroized_alerted + cs.sdc + cs.hang;
            double dc = dangerous > 0 ? 100.0 * (cs.recovered + cs.zeroized_alerted) / dangerous : 100.0;
            double sdc_pct = eff > 0 ? 100.0 * cs.sdc / eff : 0.0;

            std::ostringstream ciss;
            if (cs.sdc == 0) {
                ciss << "Ro3 UB<=" << std::fixed << std::setprecision(2) << (ci.hi * 100.0) << "%";
            } else {
                ciss << "W[" << std::fixed << std::setprecision(2) << (ci.lo * 100.0) << ","
                     << (ci.hi * 100.0) << "]% (+-" << (ci.half_width * 100.0) << "%)";
            }

            std::cout << std::left << std::setw(14) << submod_name(sm) << " | "
                      << std::setw(10) << fmodel_name(fm) << " | "
                      << std::right << std::setw(4) << eff << " (" << std::setw(4) << cs.no_op << ") | "
                      << std::setw(3) << cs.recovered << " | "
                      << std::setw(4) << cs.zeroized_alerted << " | "
                      << std::setw(3) << cs.sdc << " | "
                      << std::setw(4) << cs.masked_benign << " | "
                      << std::setw(4) << cs.hang << " | "
                      << std::fixed << std::setprecision(2) << std::setw(5) << sdc_pct << "% | "
                      << std::left << std::setw(25) << ciss.str() << " | "
                      << std::right << std::setw(6) << dc << "%\n";
            if (fm == FModel::MBU2 && (cs.intra_mbu_sdc > 0 || cs.inter_mbu_sdc > 0)) {
                std::cout << "    (MBU breakdown: intra_byte=" << cs.intra_mbu_sdc << "/" << cs.intra_mbu_total
                          << " SDC, inter_byte=" << cs.inter_mbu_sdc << "/" << cs.inter_mbu_total << " SDC)\n";
            }
            table[{submod_name(sm), fmodel_name(fm)}] = cs;
            ci_table[{submod_name(sm), fmodel_name(fm)}] = ci;
            if (fm != FModel::MBU2) {
                single_bit_sdc += cs.sdc;
                single_bit_hang += cs.hang;
            } else {
                mbu_sdc += cs.sdc + cs.hang;
            }
        }
    }
    csv_ofs.close();

    // Part C: Latent Fault Self-Test campaign
    auto lat_res = run_latent_selftest(tb, vecs[0]);
    int st_det = 0, imm_safe = 0, lat_undet = 0;
    std::map<std::string, std::pair<int, int>> grp_cnt; // detected_or_safe, total
    std::cout << "\n=== LATENT FAULT SELF-TEST (CTRL.SELF_TEST) ===\n";
    for (const auto& lr : lat_res) {
        bool ok_l = (lr.outcome != "latent_undetected");
        if (lr.outcome == "st_detected") st_det++;
        else if (lr.outcome == "safe_immediate_alert") imm_safe++;
        else lat_undet++;
        grp_cnt[lr.group].second++;
        if (ok_l) grp_cnt[lr.group].first++;
        std::cout << "  " << std::left << std::setw(18) << lr.group
                  << " " << std::setw(20) << lr.name
                  << " " << std::setw(4) << lr.model
                  << " -> " << lr.outcome << "\n";
    }
    int lat_total = static_cast<int>(lat_res.size());
    double dc_mpf_l = lat_total > 0 ? 100.0 * (st_det + imm_safe) / lat_total : 0.0;
    std::cout << "LATENT_SUMMARY total=" << lat_total << " st_detected=" << st_det
              << " safe_immediate_alert=" << imm_safe << " latent_undetected=" << lat_undet
              << " DC_MPF_L=" << std::fixed << std::setprecision(2) << dc_mpf_l << "%\n";

    // Write JSON report
    std::ofstream jfs(json_path);
    jfs << "{\n";
    jfs << "  \"cfg_mode\": " << TEST_CFG_MODE << ",\n";
    jfs << "  \"seed\": " << seed << ",\n";
    jfs << "  \"trials_mode\": \"" << (trials_arg > 0 ? ("fixed_" + std::to_string(trials_arg)) : "auto_ci95_1pct") << "\",\n";
    jfs << "  \"hang_cycle_limit\": " << HANG_CYCLE_LIMIT << ",\n";
    jfs << "  \"ci_formula\": \"" << ci_formula << "\",\n";
    jfs << "  \"all_ci_met\": " << (all_ci_met ? "true" : "false") << ",\n";
    jfs << "  \"csv_path\": \"" << csv_path << "\",\n";
    jfs << "  \"hybrid_policy_pass\": " << (hybrid_ok ? "true" : "false") << ",\n";
    jfs << "  \"cells\": [\n";
    bool first = true;
    for (const auto& kv : table) {
        if (!first) jfs << ",\n";
        first = false;
        const auto& cs = kv.second;
        const auto& ci = ci_table[kv.first];
        int eff = cs.total - cs.no_op;
        int dangerous = cs.recovered + cs.zeroized_alerted + cs.sdc + cs.hang;
        double dc = dangerous > 0 ? 100.0 * (cs.recovered + cs.zeroized_alerted) / dangerous : 100.0;
        double sdc_pct = eff > 0 ? 100.0 * cs.sdc / eff : 0.0;
        jfs << "    {\"submodule\": \"" << kv.first.first << "\", \"fault_model\": \"" << kv.first.second
            << "\", \"total\": " << cs.total << ", \"no_op\": " << cs.no_op
            << ", \"eff_trials\": " << eff << ", \"recovered\": " << cs.recovered
            << ", \"zeroized_alerted\": " << cs.zeroized_alerted << ", \"sdc\": " << cs.sdc
            << ", \"masked_benign\": " << cs.masked_benign << ", \"hang\": " << cs.hang
            << ", \"intra_mbu_total\": " << cs.intra_mbu_total << ", \"intra_mbu_sdc\": " << cs.intra_mbu_sdc
            << ", \"inter_mbu_total\": " << cs.inter_mbu_total << ", \"inter_mbu_sdc\": " << cs.inter_mbu_sdc
            << ", \"sdc_pct\": " << std::fixed << std::setprecision(4) << sdc_pct
            << ", \"sdc_ci_lo_pct\": " << (ci.lo * 100.0)
            << ", \"sdc_ci_hi_pct\": " << (ci.hi * 100.0)
            << ", \"sdc_ci_half_pct\": " << (ci.half_width * 100.0)
            << ", \"ci_method\": \"" << ci.method
            << "\", \"ci_met\": " << (ci.met ? "true" : "false")
            << ", \"dc_spf_pct\": " << dc << "}";
    }
    jfs << "\n  ],\n";
    jfs << "  \"latent\": {\n";
    jfs << "    \"total\": " << lat_total << ", \"st_detected\": " << st_det
        << ", \"safe_immediate_alert\": " << imm_safe << ", \"latent_undetected\": " << lat_undet
        << ", \"dc_mpf_l_pct\": " << std::fixed << std::setprecision(4) << dc_mpf_l << ",\n";
    jfs << "    \"by_group\": {\n";
    bool gfirst = true;
    for (const auto& gk : grp_cnt) {
        if (!gfirst) jfs << ",\n";
        gfirst = false;
        double gd = gk.second.second > 0 ? 100.0 * gk.second.first / gk.second.second : 0.0;
        jfs << "      \"" << gk.first << "\": {\"caught\": " << gk.second.first
            << ", \"total\": " << gk.second.second << ", \"dc_mpf_l_pct\": "
            << std::fixed << std::setprecision(4) << gd << "}";
    }
    jfs << "\n    }\n  }\n}\n";
    jfs.close();

    // Gate check: CFG=0 is baseline (expected to show SDC), CFG=1,2 must satisfy hybrid policy, 0 SB-SDC/HANG & DC_MPF_L >= 95%
    if (TEST_CFG_MODE == 0) {
        bool base_ok = (trials_arg > 0) || all_ci_met;
        std::cout << "CI_MET=" << (all_ci_met ? "PASS" : "FAIL") << "\n";
        std::cout << "TB_RESULT: " << (base_ok ? "GATE5_BASELINE_DONE" : "GATE5_BASELINE_CI_FAIL") << "\n";
        return base_ok ? 0 : 1;
    }
    // Gate 5 requires 0% SDC and 0 HANG for every single-bit fault (SEU, SA0/SA1) in hardened/DMR configs;
    // Adjacent 2-bit MBU must also be SDC-free in CFG 2 (lockstep datapath + interleaved input parity);
    // in CFG 1 it is a reported limitation of byte parity and not part of the pass criterion.
    std::cout << "SINGLE_BIT_SDC total=" << single_bit_sdc << " SINGLE_BIT_HANG total=" << single_bit_hang
              << " MBU_SDC_HANG total=" << mbu_sdc
              << " CI_MET=" << (all_ci_met ? "PASS" : "FAIL") << "\n";
    bool pass = hybrid_ok && (dc_mpf_l >= 95.0) && (single_bit_sdc == 0) && (single_bit_hang == 0) &&
                (TEST_CFG_MODE != 2 || mbu_sdc == 0) &&
                ((trials_arg > 0) || all_ci_met);
    std::cout << "TB_RESULT: " << (pass ? "GATE5_PASS" : "GATE5_FAIL") << "\n";
    return pass ? 0 : 1;
}
