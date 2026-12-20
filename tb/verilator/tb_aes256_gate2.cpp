// File: tb/verilator/tb_aes256_gate2.cpp
// Gate 2 Verilator C++ harness verifying NIST FIPS 197 golden vectors and exact 16-cycle latency.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "Vaes256_axi.h"
#include "Vaes256_axi___024root.h"
#include "verilated.h"

static constexpr uint32_t AES_BASE     = 0x80000000u;
static constexpr uint32_t REG_KEY0     = AES_BASE + 0x00u;
static constexpr uint32_t REG_DIN0     = AES_BASE + 0x20u;
static constexpr uint32_t REG_DOUT0    = AES_BASE + 0x30u;
static constexpr uint32_t REG_CTRL     = AES_BASE + 0x40u;
static constexpr uint32_t REG_STATUS   = AES_BASE + 0x44u;
static constexpr uint32_t REG_VERSION  = AES_BASE + 0x48u;

static constexpr uint32_t CTRL_START    = (1u << 0);
static constexpr uint32_t CTRL_IRQ_EN   = (1u << 3);
static constexpr uint32_t CTRL_RETRY_EN = (1u << 4);

static constexpr uint32_t STAT_BUSY     = (1u << 0);
static constexpr uint32_t STAT_DONE     = (1u << 1);
static constexpr uint32_t STAT_RETRY    = (1u << 2);
static constexpr uint32_t STAT_ALERT    = (1u << 3);

struct VectorEntry {
    std::string tag;
    int reload_key;
    uint32_t key[8];
    uint32_t pt[4];
    uint32_t ct[4];
};

static void parse_hex_words(const std::string& hex, uint32_t* words, size_t nwords) {
    if (hex.size() != nwords * 8) {
        std::cerr << "ERROR: bad hex length " << hex.size() << " expected " << nwords * 8 << "\n";
        std::exit(2);
    }
    for (size_t i = 0; i < nwords; ++i) {
        words[i] = static_cast<uint32_t>(std::stoul(hex.substr(i * 8, 8), nullptr, 16));
    }
}

static std::string category_of(const std::string& tag) {
    if (tag.rfind("FIPS197_C3", 0) == 0) return "FIPS197_C3";
    if (tag.rfind("RANDOM_ECB_", 0) == 0) return "RANDOM_ECB";
    if (tag.rfind("MONTE_CARLO_", 0) == 0) return "MONTE_CARLO";
    if (tag.rfind("CORNER_", 0) == 0) return "CORNER";
    if (tag.rfind("B2B_WARM_", 0) == 0) return "B2B_WARM";
    if (tag.rfind("B2B_COLD_", 0) == 0) return "B2B_COLD";
    return "OTHER";
}

class AesAxiHarness {
public:
    Vaes256_axi dut;
    uint64_t cycle = 0;
    uint32_t current_busy_len = 0;
    bool prev_core_busy = false;
    uint32_t last_core_busy_len = 0;

    AesAxiHarness() {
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

        // Track exact cycle count while core_busy is asserted.
        bool core_busy = (dut.rootp->aes256_axi__DOT__core_busy != 0);
        if (core_busy) {
            current_busy_len++;
        } else if (prev_core_busy) {
            last_core_busy_len = current_busy_len;
            current_busy_len = 0;
        }
        prev_core_busy = core_busy;
    }

    void reset(int cycles = 8) {
        dut.aresetn = 0;
        dut.s_axi_awvalid = 0;
        dut.s_axi_wvalid = 0;
        dut.s_axi_bready = 0;
        dut.s_axi_arvalid = 0;
        dut.s_axi_rready = 0;
        prev_core_busy = false;
        current_busy_len = 0;
        last_core_busy_len = 0;
        for (int i = 0; i < cycles; ++i) tick();
        dut.aresetn = 1;
        tick();
    }

    uint8_t axi_write(uint32_t addr, uint32_t data, uint8_t strb = 0xF) {
        dut.s_axi_awaddr = addr;
        dut.s_axi_awvalid = 1;
        dut.s_axi_wdata = data;
        dut.s_axi_wstrb = strb;
        dut.s_axi_wvalid = 1;
        dut.s_axi_bready = 1;

        bool aw_done = false, w_done = false;
        int guard = 0;
        while (!(aw_done && w_done)) {
            if (!aw_done && dut.s_axi_awready) aw_done = true;
            if (!w_done && dut.s_axi_wready) w_done = true;
            tick();
            if (aw_done) dut.s_axi_awvalid = 0;
            if (w_done) dut.s_axi_wvalid = 0;
            if (++guard > 32) {
                std::cerr << "FATAL: AXI write handshake timeout at 0x" << std::hex << addr << "\n";
                std::exit(1);
            }
        }
        guard = 0;
        while (!dut.s_axi_bvalid) {
            tick();
            if (++guard > 32) {
                std::cerr << "FATAL: AXI BVALID timeout at 0x" << std::hex << addr << "\n";
                std::exit(1);
            }
        }
        uint8_t resp = dut.s_axi_bresp;
        tick();
        dut.s_axi_bready = 0;
        return resp;
    }

    uint32_t axi_read(uint32_t addr, uint8_t* resp_out = nullptr) {
        dut.s_axi_araddr = addr;
        dut.s_axi_arvalid = 1;
        dut.s_axi_rready = 1;

        int guard = 0;
        while (!dut.s_axi_arready) {
            tick();
            if (++guard > 32) {
                std::cerr << "FATAL: AXI ARREADY timeout at 0x" << std::hex << addr << "\n";
                std::exit(1);
            }
        }
        tick();
        dut.s_axi_arvalid = 0;

        guard = 0;
        while (!dut.s_axi_rvalid) {
            tick();
            if (++guard > 32) {
                std::cerr << "FATAL: AXI RVALID timeout at 0x" << std::hex << addr << "\n";
                std::exit(1);
            }
        }
        uint32_t val = dut.s_axi_rdata;
        if (resp_out) *resp_out = dut.s_axi_rresp;
        tick();
        dut.s_axi_rready = 0;
        return val;
    }
};

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <gate2_vectors.txt>\n";
        return 2;
    }

    std::ifstream ifs(argv[1]);
    if (!ifs) {
        std::cerr << "ERROR: cannot open vectors file: " << argv[1] << "\n";
        return 2;
    }

    std::vector<VectorEntry> vecs;
    std::string line;
    while (std::getline(ifs, line)) {
        if (line.empty()) continue;
        std::istringstream iss(line);
        VectorEntry v;
        std::string k_hex, p_hex, c_hex;
        if (!(iss >> v.tag >> v.reload_key >> k_hex >> p_hex >> c_hex)) {
            std::cerr << "ERROR: malformed line: " << line << "\n";
            return 2;
        }
        parse_hex_words(k_hex, v.key, 8);
        parse_hex_words(p_hex, v.pt, 4);
        parse_hex_words(c_hex, v.ct, 4);
        vecs.push_back(v);
    }

    AesAxiHarness tb;
    tb.reset(10);

    uint8_t resp = 0;
    uint32_t ver = tb.axi_read(REG_VERSION, &resp);
    if (resp != 0 || ver != 0xAE520100u) {
        std::cerr << "FAIL: IP_VERSION mismatch got 0x" << std::hex << ver << " resp=" << (int)resp << "\n";
        return 1;
    }
    uint32_t init_status = tb.axi_read(REG_STATUS, &resp);
    uint32_t cfg_id = (init_status >> 16) & 0x3u;
    std::cout << "GATE2_START cfg_id=" << cfg_id << " ip_version=0x" << std::hex << ver << std::dec
              << " total_vectors=" << vecs.size() << "\n";

    std::map<std::string, int> cat_pass, cat_fail;
    int total_pass = 0, total_fail = 0;
    uint32_t min_lat = 9999, max_lat = 0;

    for (const auto& v : vecs) {
        std::string cat = category_of(v.tag);
        if (v.reload_key) {
            for (int i = 0; i < 8; ++i) {
                uint8_t br = tb.axi_write(REG_KEY0 + 4u * i, v.key[i]);
                if (br != 0) {
                    std::cerr << "FAIL [" << v.tag << "] KEY" << i << " BRESP=" << (int)br << "\n";
                    total_fail++;
                    cat_fail[cat]++;
                }
            }
        }
        for (int i = 0; i < 4; ++i) {
            uint8_t br = tb.axi_write(REG_DIN0 + 4u * i, v.pt[i]);
            if (br != 0) {
                std::cerr << "FAIL [" << v.tag << "] DIN" << i << " BRESP=" << (int)br << "\n";
                total_fail++;
                cat_fail[cat]++;
            }
        }

        tb.last_core_busy_len = 0;
        uint8_t sr = tb.axi_write(REG_CTRL, CTRL_START | CTRL_IRQ_EN | CTRL_RETRY_EN);
        if (sr != 0) {
            std::cerr << "FAIL [" << v.tag << "] CTRL BRESP=" << (int)sr << "\n";
            total_fail++;
            cat_fail[cat]++;
            continue;
        }

        // Wait for encryption completion via STATUS polling
        uint32_t st = 0;
        int polls = 0;
        bool saw_done = false;
        while (polls < 64) {
            st = tb.axi_read(REG_STATUS, &resp);
            if (resp == 0 && (st & STAT_DONE) && !(st & STAT_BUSY)) {
                saw_done = true;
                break;
            }
            polls++;
        }

        if (!saw_done) {
            std::cerr << "FAIL [" << v.tag << "] timeout waiting for DONE (status=0x" << std::hex << st << ")\n";
            total_fail++;
            cat_fail[cat]++;
            continue;
        }

        uint32_t got[4];
        bool ok = true;
        for (int i = 0; i < 4; ++i) {
            got[i] = tb.axi_read(REG_DOUT0 + 4u * i, &resp);
            if (resp != 0 || got[i] != v.ct[i]) ok = false;
        }

        uint32_t lat = tb.last_core_busy_len;
        if (lat < min_lat) min_lat = lat;
        if (lat > max_lat) max_lat = lat;

        if (lat != 16u) {
            std::cerr << "FAIL [" << v.tag << "] latency=" << lat << " (expected exact 16)\n";
            ok = false;
        }
        if ((st & (STAT_ALERT | STAT_RETRY)) != 0 || tb.dut.irq != 0) {
            std::cerr << "FAIL [" << v.tag << "] unexpected fault/retry status=0x" << std::hex << st
                      << " irq=" << (int)tb.dut.irq << std::dec << "\n";
            ok = false;
        }

        if (!ok) {
            std::cerr << "FAIL [" << v.tag << "] CT mismatch: got="
                      << std::hex << std::setfill('0')
                      << std::setw(8) << got[0] << std::setw(8) << got[1]
                      << std::setw(8) << got[2] << std::setw(8) << got[3]
                      << " exp="
                      << std::setw(8) << v.ct[0] << std::setw(8) << v.ct[1]
                      << std::setw(8) << v.ct[2] << std::setw(8) << v.ct[3]
                      << std::dec << "\n";
            total_fail++;
            cat_fail[cat]++;
        } else {
            total_pass++;
            cat_pass[cat]++;
        }
    }

    std::cout << "=== GATE 2 CATEGORY SUMMARY (CFG_MODE=" << cfg_id << ") ===\n";
    for (const char* cat : {"FIPS197_C3", "RANDOM_ECB", "MONTE_CARLO", "CORNER", "B2B_WARM", "B2B_COLD"}) {
        std::cout << "  " << std::left << std::setw(14) << cat
                  << " pass=" << cat_pass[cat] << " fail=" << cat_fail[cat] << "\n";
    }
    std::cout << "CORE_BUSY_LATENCY_CYCLES min=" << min_lat << " max=" << max_lat << "\n";
    std::cout << "TOTAL pass=" << total_pass << " fail=" << total_fail << "\n";

    if (total_fail == 0 && min_lat == 16u && max_lat == 16u) {
        std::cout << "TB_RESULT: GATE2_PASS\n";
        return 0;
    }
    std::cout << "TB_RESULT: GATE2_FAIL\n";
    return 1;
}
