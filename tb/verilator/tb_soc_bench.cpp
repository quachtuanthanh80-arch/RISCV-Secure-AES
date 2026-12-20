// File: tb/verilator/tb_soc_bench.cpp
// Gate 2B Verilator C++ runner executing bare-metal RV32I AES-256 benchmark on top_module_axi.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>

#include "Vtop_module_axi.h"
#include "Vtop_module_axi___024root.h"
#include "verilated.h"

static constexpr uint32_t IMEM_WORDS = 4096;
static constexpr uint32_t DMEM_WORDS = 1024;
static constexpr uint32_t MARKER_IDX = 0x20u >> 2;
static constexpr uint32_t MAILBOX_IDX = 0x40u >> 2;

static void load_hex(const std::string& path, uint32_t* dst, uint32_t max_words) {
    std::ifstream ifs(path);
    if (!ifs) {
        std::cerr << "ERROR: cannot open hex file " << path << "\n";
        std::exit(2);
    }
    std::string line;
    uint32_t idx = 0;
    while (std::getline(ifs, line) && idx < max_words) {
        if (line.empty()) continue;
        dst[idx++] = static_cast<uint32_t>(std::stoul(line, nullptr, 16));
    }
}

static void parse_hex4(const std::string& hex, uint32_t out[4]) {
    for (int i = 0; i < 4; ++i) {
        out[i] = static_cast<uint32_t>(std::stoul(hex.substr(i * 8, 8), nullptr, 16));
    }
}

static bool match4(const uint32_t a[4], const uint32_t b[4]) {
    return a[0] == b[0] && a[1] == b[1] && a[2] == b[2] && a[3] == b[3];
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    if (argc < 4) {
        std::cerr << "Usage: " << argv[0] << " <bench_imem.hex> <bench_dmem.hex> <bench_golden.txt>\n";
        return 2;
    }

    std::ifstream gfs(argv[3]);
    std::string cold_hex, warm_hex;
    if (!(gfs >> cold_hex >> warm_hex)) {
        std::cerr << "ERROR: cannot parse golden file " << argv[3] << "\n";
        return 2;
    }
    uint32_t exp_cold[4], exp_warm[4];
    parse_hex4(cold_hex, exp_cold);
    parse_hex4(warm_hex, exp_warm);

    Vtop_module_axi dut;
    dut.clk = 0;
    dut.rst_n = 0;
    dut.test_mode = 0;
    dut.eval();

    load_hex(argv[1], dut.rootp->top_module_axi__DOT__u_cpu__DOT__u_imem__DOT__RAM.m_storage, IMEM_WORDS);
    load_hex(argv[2], dut.rootp->top_module_axi__DOT__u_dmem_axi__DOT__u_ram__DOT__RAM.m_storage, DMEM_WORDS);

    auto tick = [&]() {
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
    };

    for (int i = 0; i < 10; ++i) tick();
    dut.rst_n = 1;

    uint64_t cycle = 0;
    uint32_t last_marker = 0;
    uint64_t hw_cold_s = 0, hw_cold_e = 0;
    uint64_t hw_warm_s = 0, hw_warm_e = 0;
    uint64_t sw_cold_s = 0, sw_cold_e = 0;
    uint64_t sw_warm_s = 0, sw_warm_e = 0;
    bool done = false;

    const uint64_t MAX_CYCLES = 1000000;
    while (cycle < MAX_CYCLES) {
        tick();
        cycle++;

        uint32_t marker = dut.rootp->top_module_axi__DOT__u_dmem_axi__DOT__u_ram__DOT__RAM[MARKER_IDX];
        if (marker != last_marker) {
            last_marker = marker;
            if (marker == 0x1001u) hw_cold_s = cycle;
            else if (marker == 0x1002u) hw_cold_e = cycle;
            else if (marker == 0x2001u) hw_warm_s = cycle;
            else if (marker == 0x2002u) hw_warm_e = cycle;
            else if (marker == 0x3001u) sw_cold_s = cycle;
            else if (marker == 0x3002u) sw_cold_e = cycle;
            else if (marker == 0x4001u) sw_warm_s = cycle;
            else if (marker == 0x4002u) sw_warm_e = cycle;
            else if (marker == 0xCAFEBABEu || (marker & 0xFFFF0000u) == 0xDEAD0000u) {
                done = true;
                break;
            }
        }
    }

    if (!done) {
        std::cerr << "FAIL: Firmware timeout after " << cycle << " cycles (last_marker=0x"
                  << std::hex << last_marker << std::dec << ")\n";
        std::cout << "TB_RESULT: GATE2B_FAIL\n";
        return 1;
    }

    auto& dmem = dut.rootp->top_module_axi__DOT__u_dmem_axi__DOT__u_ram__DOT__RAM;
    uint32_t hw_cold_ct[4], sw_cold_ct[4], hw_warm_ct[4], sw_warm_ct[4];
    for (int i = 0; i < 4; ++i) {
        hw_cold_ct[i] = dmem[MAILBOX_IDX + i];
        sw_cold_ct[i] = dmem[MAILBOX_IDX + 4 + i];
        hw_warm_ct[i] = dmem[MAILBOX_IDX + 8 + i];
        sw_warm_ct[i] = dmem[MAILBOX_IDX + 12 + i];
    }
    uint32_t fail_mask = dmem[MAILBOX_IDX + 16];
    uint32_t warm_n = dmem[MAILBOX_IDX + 17];

    auto fmt4 = [](const uint32_t w[4]) {
        std::ostringstream oss;
        oss << std::hex << std::setfill('0')
            << std::setw(8) << w[0] << std::setw(8) << w[1]
            << std::setw(8) << w[2] << std::setw(8) << w[3];
        return oss.str();
    };

    std::cout << "MARKER=0x" << std::hex << last_marker << std::dec
              << " total_sim_cycles=" << cycle
              << " fail_mask=0x" << std::hex << fail_mask << std::dec
              << " warm_blocks=" << warm_n << "\n";
    std::cout << "  EXP_COLD_C3 : " << fmt4(exp_cold) << "\n";
    std::cout << "  HW_COLD_CT  : " << fmt4(hw_cold_ct) << "\n";
    std::cout << "  SW_COLD_CT  : " << fmt4(sw_cold_ct) << "\n";
    std::cout << "  EXP_WARM_15 : " << fmt4(exp_warm) << "\n";
    std::cout << "  HW_WARM_CT  : " << fmt4(hw_warm_ct) << "\n";
    std::cout << "  SW_WARM_CT  : " << fmt4(sw_warm_ct) << "\n";

    uint64_t hw_cold_cyc = hw_cold_e - hw_cold_s;
    uint64_t sw_cold_cyc = sw_cold_e - sw_cold_s;
    uint64_t hw_warm_tot = hw_warm_e - hw_warm_s;
    uint64_t sw_warm_tot = sw_warm_e - sw_warm_s;
    double hw_warm_avg = warm_n ? (double)hw_warm_tot / warm_n : 0.0;
    double sw_warm_avg = warm_n ? (double)sw_warm_tot / warm_n : 0.0;

    std::cout << std::fixed << std::setprecision(2);
    std::cout << "BENCH_COLD_1BLK  hw_cycles=" << hw_cold_cyc << " sw_cycles=" << sw_cold_cyc
              << " speedup=" << (hw_cold_cyc ? (double)sw_cold_cyc / hw_cold_cyc : 0.0) << "x\n";
    std::cout << "BENCH_WARM_" << warm_n << "BLK hw_total=" << hw_warm_tot << " (avg=" << hw_warm_avg
              << "/blk) sw_total=" << sw_warm_tot << " (avg=" << sw_warm_avg
              << "/blk) speedup=" << (hw_warm_tot ? (double)sw_warm_tot / hw_warm_tot : 0.0) << "x\n";

    bool ok = (last_marker == 0xCAFEBABEu) && (fail_mask == 0u) &&
              match4(hw_cold_ct, exp_cold) && match4(sw_cold_ct, exp_cold) &&
              match4(hw_warm_ct, exp_warm) && match4(sw_warm_ct, exp_warm) &&
              (dut.irq == 0);

    if (ok) {
        std::cout << "TB_RESULT: GATE2B_PASS\n";
        return 0;
    }
    std::cout << "TB_RESULT: GATE2B_FAIL\n";
    return 1;
}
