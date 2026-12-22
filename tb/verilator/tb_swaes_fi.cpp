// tb_swaes_fi.cpp
// Flip-flop fault list on the protected secworks/aes wrapper, judged at the result register and by two software drivers.
#include <cstdio>
#include <cstdlib>
#include <map>
#include <random>
#include <string>
#include <tuple>
#include <vector>
#include "Vswaes_ft.h"
#include "Vswaes_ft___024root.h"
#include "matched_fi_common.h"
#include "verilated.h"

struct Reg { std::string n; uint8_t* p; int bits; int stride; };
enum Phase { KEY_LOAD, KEY_EXPAND, BLOCK_LOAD, ENCRYPT, READ, TAIL };
static const char* PHASE[] = {"key_load", "key_expand", "block_load", "encrypt", "read", "tail"};
static const int WRITE_IDLE = 1, READ_IDLE = 2, MAX_POLLS = 120;
static const uint32_t S_READY = 1, S_VALID = 2, S_RETRY = 4, S_ALERT = 8;

struct Work { uint32_t k[8], p[4], c[4]; };
struct Result { Outcome block, sw_now, sw_fixed; long phase_end[5], end; };

struct Bench {
    Vswaes_ft* d;
    long cyc = 0, inj = -1, inj2 = -1, done_at = -1;
    uint8_t* ip = nullptr;
    uint8_t im = 0;
    bool hung = false, armed = false, snap = false, sretry = false, salert = false;
    uint32_t sdout[4] = {};

#define TOP(x) d->rootp->swaes_ft__DOT__##x
    void tick() {
        d->clk = 0; d->eval(); d->clk = 1; d->eval();
        if (cyc == inj || cyc == inj2) { *ip ^= im; d->eval(); }
        cyc++;
        if (armed && !snap && ((TOP(valid_reg) && !TOP(busy)) || TOP(alert_q))) {
            snap = true;
            done_at = cyc;
            for (int i = 0; i < 4; i++) sdout[i] = TOP(result_reg)[3 - i];
            sretry = TOP(retry_occurred_q);
            salert = TOP(alert_q);
        }
    }
    void wr(uint8_t a, uint32_t v) {
        if (hung) return;
        d->cs = 1; d->we = 1; d->address = a; d->write_data = v;
        tick();
        d->cs = 0; d->we = 0;
        for (int i = 0; i < WRITE_IDLE; i++) tick();
    }
    uint32_t rd(uint8_t a) {
        if (hung) return 0;
        for (int i = 0; i < READ_IDLE; i++) tick();
        d->cs = 1; d->we = 0; d->address = a; d->eval();
        uint32_t v = d->read_data;
        tick();
        d->cs = 0;
        return v;
    }
    uint32_t wait(uint32_t mask) {
        for (int i = 0; i < MAX_POLLS && !hung; i++) {
            uint32_t s = rd(0x09);
            if ((s & mask) == mask || (s & S_ALERT)) return s;
        }
        hung = true;
        return 0;
    }
    void read_result(uint32_t* q) { for (int i = 0; i < 4; i++) q[i] = rd(uint8_t(0x30 + i)); }
};

static Result run(Vswaes_ft* d, const Work& w, long inj, uint8_t* p, uint8_t m, long inj2 = -1) {
    Bench t;
    t.d = d;
    d->reset_n = 0; d->cs = 0; d->we = 0;
    for (int i = 0; i < 3; i++) t.tick();
    d->reset_n = 1;
    t.tick();
    t.cyc = 0; t.inj = inj; t.inj2 = inj2; t.ip = p; t.im = m;
    Result out;
    for (int i = 0; i < 8; i++) t.wr(uint8_t(0x10 + i), w.k[i]);
    t.wr(0x0a, 3);
    out.phase_end[KEY_LOAD] = t.cyc;
    t.wr(0x08, 1);
    uint32_t alert = t.wait(S_READY) & S_ALERT;
    out.phase_end[KEY_EXPAND] = t.cyc;
    for (int i = 0; i < 4; i++) t.wr(uint8_t(0x20 + i), w.p[i]);
    out.phase_end[BLOCK_LOAD] = t.cyc;
    t.armed = true;
    t.wr(0x08, 2);
    uint32_t q[4] = {}, st = t.wait(S_READY | S_VALID) | alert;
    t.read_result(q);
    out.phase_end[ENCRYPT] = t.done_at;
    out.phase_end[READ] = t.cyc;
    out.sw_now = judge(q, w.c, t.hung, st & S_ALERT, st & S_RETRY);
    for (int i = 0; i < 3 && !t.hung; i++) {
        uint32_t s = t.rd(0x09);
        bool same = (s & S_READY) && (s & S_VALID) && !((s ^ st) & S_RETRY);
        if (same || (s & S_ALERT)) { st |= s & S_ALERT; break; }
        st = t.wait(S_READY | S_VALID) | (st & S_ALERT);
        t.read_result(q);
    }
    out.sw_fixed = judge(q, w.c, t.hung, st & S_ALERT, st & S_RETRY);
    out.block = judge(t.sdout, w.c, !t.snap, t.snap && t.salert, t.sretry);
    out.end = t.cyc;
    return out;
}

// Checks the wrapper before measuring: a single datapath fault, a second fault during the retry, and zeroization on alert.
static int selftest(Vswaes_ft* d, const Work& w, const Result& g, const std::vector<Reg>& R, uint8_t* p, int prot) {
    int bad = 0;
    long alerts = 0;
    long mid = (g.phase_end[BLOCK_LOAD] + g.phase_end[ENCRYPT]) / 2;
    Outcome one = run(d, w, mid, p, 0x20).sw_fixed;
    if (one != (prot ? RECOVERED : SILENT_WRONG)) { printf("SELFTEST_FAIL single_fault outcome=%s\n", OUTCOME[one]); bad++; }
    for (long c2 = mid + 1; prot && c2 < mid + 160; c2++) {
        Outcome two = run(d, w, mid, p, 0x20, c2).sw_fixed;
        if (two != CORRECT && two != RECOVERED && two != DETECTED) { printf("SELFTEST_FAIL second_fault cycle=%ld outcome=%s\n", c2, OUTCOME[two]); bad++; }
        if (!TOP(alert_q)) continue;
        alerts++;
        uint32_t left = 0;
        for (int i = 0; i < 8; i++) left |= TOP(key_reg)[i];
        for (int i = 0; i < 4; i++) left |= TOP(block_reg)[i] | TOP(result_reg)[i];
        if (left) { printf("SELFTEST_FAIL not_zeroized cycle=%ld\n", c2); bad++; }
    }
    if (prot && !alerts) { printf("SELFTEST_FAIL no_alert\n"); bad++; }
    // Interface faults: inputs are hit just before use, the result between two reads.
    struct { const char* n; long at; Outcome want; } hit[] = {
        {"if.key_reg", g.phase_end[KEY_LOAD], IFP ? DETECTED : SILENT_WRONG}, {"if.keylen_reg", g.phase_end[KEY_LOAD], IFP ? DETECTED : SILENT_WRONG},
        {"if.block_reg", g.phase_end[BLOCK_LOAD], IFP ? DETECTED : SILENT_WRONG}, {"if.result_reg", g.phase_end[READ] - 2, IFP ? RECOVERED : SILENT_MIXED}};
    for (auto& h : hit) {
        uint8_t* q = nullptr;
        for (auto& x : R) if (x.n == h.n) q = x.p;
        Outcome got = run(d, w, h.at, q, 1).sw_fixed;
        uint32_t left = 0;
        for (int i = 0; i < 8; i++) left |= TOP(key_reg)[i];
        bool wiped = h.want != DETECTED || !left;
        if (got != h.want || !wiped) { printf("SELFTEST_FAIL %s want=%s got=%s wiped=%d\n", h.n, OUTCOME[h.want], OUTCOME[got], wiped); bad++; }
    }
    printf("SELFTEST %s ifp=%d prot=%d single=%s alerts=%ld\n", bad ? "FAIL" : "PASS", IFP, prot, OUTCOME[one], alerts);
    return bad ? 1 : 0;
}

int main(int argc, char** argv) {
    if (argc < 5) { printf("usage: %s <prot> <commit> <workload> <out.csv>\n", argv[0]); return 2; }
    int prot = atoi(argv[1]), commit = atoi(argv[2]), wl = atoi(argv[3]);
    Aes aes;
    Work w;
    std::mt19937 rng(20261222u + uint32_t(wl));
    for (int i = 0; i < 12; i++) {
        uint32_t fips = i < 8 ? 0x00010203u + 0x04040404u * uint32_t(i) : 0x00112233u + 0x44444444u * uint32_t(i - 8);
        uint32_t v = wl == 0 ? fips : wl == 1 ? 0u : uint32_t(rng());
        (i < 8 ? w.k[i] : w.p[i - 8]) = v;
    }
    aes.enc(w.k, w.p, w.c);
    if (wl == 0 && (w.c[0] != 0x8ea2b7ca || w.c[3] != 0x4b496089)) { printf("REFERENCE_AES_FAIL\n"); return 1; }
    VerilatedContext ctx;
    Vswaes_ft* d = new Vswaes_ft(&ctx);
    std::vector<Reg> R;
#define T(x) (uint8_t*)&d->rootp->swaes_ft__DOT__##x
#define ADD(name, x, bits, stride) R.push_back({name, T(x), bits, stride});
#define A(x) g_core__DOT__u_a__DOT__##x
#define CORE(pre, A) \
    ADD(pre "core.result_valid_reg", A(result_valid_reg), 1, 8) ADD(pre "core.ready_reg", A(ready_reg), 1, 8) \
    ADD(pre "core.aes_core_ctrl_reg", A(aes_core_ctrl_reg), 2, 8) \
    ADD(pre "enc.block_w0_reg", A(enc_block__DOT__block_w0_reg), 32, 32) ADD(pre "enc.block_w1_reg", A(enc_block__DOT__block_w1_reg), 32, 32) \
    ADD(pre "enc.block_w2_reg", A(enc_block__DOT__block_w2_reg), 32, 32) ADD(pre "enc.block_w3_reg", A(enc_block__DOT__block_w3_reg), 32, 32) \
    ADD(pre "enc.sword_ctr_reg", A(enc_block__DOT__sword_ctr_reg), 2, 8) ADD(pre "enc.round_ctr_reg", A(enc_block__DOT__round_ctr_reg), 4, 8) \
    ADD(pre "enc.ready_reg", A(enc_block__DOT__ready_reg), 1, 8) ADD(pre "enc.enc_ctrl_reg", A(enc_block__DOT__enc_ctrl_reg), 2, 8) \
    ADD(pre "dec.block_w0_reg", A(dec_block__DOT__block_w0_reg), 32, 32) ADD(pre "dec.block_w1_reg", A(dec_block__DOT__block_w1_reg), 32, 32) \
    ADD(pre "dec.block_w2_reg", A(dec_block__DOT__block_w2_reg), 32, 32) ADD(pre "dec.block_w3_reg", A(dec_block__DOT__block_w3_reg), 32, 32) \
    ADD(pre "dec.sword_ctr_reg", A(dec_block__DOT__sword_ctr_reg), 2, 8) ADD(pre "dec.round_ctr_reg", A(dec_block__DOT__round_ctr_reg), 4, 8) \
    ADD(pre "dec.ready_reg", A(dec_block__DOT__ready_reg), 1, 8) ADD(pre "dec.dec_ctrl_reg", A(dec_block__DOT__dec_ctrl_reg), 2, 8) \
    ADD(pre "key.key_mem", A(keymem__DOT__key_mem), 1920, 128) ADD(pre "key.prev_key0_reg", A(keymem__DOT__prev_key0_reg), 128, 32) \
    ADD(pre "key.prev_key1_reg", A(keymem__DOT__prev_key1_reg), 128, 32) ADD(pre "key.round_ctr_reg", A(keymem__DOT__round_ctr_reg), 4, 8) \
    ADD(pre "key.key_mem_ctrl_reg", A(keymem__DOT__key_mem_ctrl_reg), 3, 8) ADD(pre "key.ready_reg", A(keymem__DOT__ready_reg), 1, 8) \
    ADD(pre "key.rcon_reg", A(keymem__DOT__rcon_reg), 8, 8)
    ADD("if.key_reg", key_reg, 256, 32) ADD("if.block_reg", block_reg, 128, 32) ADD("if.encdec_reg", encdec_reg, 1, 8)
    ADD("if.keylen_reg", keylen_reg, 1, 8) ADD("if.init_req_q", init_req_q, 1, 8) ADD("if.next_req_q", next_req_q, 1, 8)
    ADD("if.result_reg", result_reg, 128, 32) ADD("if.valid_reg", valid_reg, 1, 8)
    ADD("wrap.st_q", st_q, 3, 8) ADD("wrap.op_q", op_q, 2, 8) ADD("wrap.core_rst_q", core_rst_q, 1, 8)
    ADD("wrap.retry_used_q", retry_used_q, 1, 8) ADD("wrap.retry_occurred_q", retry_occurred_q, 1, 8) ADD("wrap.alert_q", alert_q, 1, 8)
    CORE("a.", A)
#if IFP
    ADD("if.key_par", key_par, 32, 4) ADD("if.block_par", block_par, 16, 4) ADD("if.cfg_par", cfg_par, 1, 8) ADD("if.result_par", result_par, 16, 16)
#endif
#if PROT == 1
    ADD("a.core.result_valid_par", A(result_valid_par), 1, 8) ADD("a.core.ready_par", A(ready_par), 1, 8)
    ADD("a.core.aes_core_ctrl_par", A(aes_core_ctrl_par), 1, 8)
    ADD("a.enc.block_w0_par", A(enc_block__DOT__block_w0_par), 4, 8) ADD("a.enc.block_w1_par", A(enc_block__DOT__block_w1_par), 4, 8)
    ADD("a.enc.block_w2_par", A(enc_block__DOT__block_w2_par), 4, 8) ADD("a.enc.block_w3_par", A(enc_block__DOT__block_w3_par), 4, 8)
    ADD("a.enc.sword_ctr_par", A(enc_block__DOT__sword_ctr_par), 1, 8) ADD("a.enc.round_ctr_par", A(enc_block__DOT__round_ctr_par), 1, 8)
    ADD("a.enc.ready_par", A(enc_block__DOT__ready_par), 1, 8) ADD("a.enc.enc_ctrl_par", A(enc_block__DOT__enc_ctrl_par), 1, 8)
    ADD("a.key.key_mem_par", A(keymem__DOT__key_mem_par), 240, 16) ADD("a.key.prev_key0_par", A(keymem__DOT__prev_key0_par), 16, 16)
    ADD("a.key.prev_key1_par", A(keymem__DOT__prev_key1_par), 16, 16) ADD("a.key.round_ctr_par", A(keymem__DOT__round_ctr_par), 1, 8)
    ADD("a.key.key_mem_ctrl_par", A(keymem__DOT__key_mem_ctrl_par), 1, 8) ADD("a.key.ready_par", A(keymem__DOT__ready_par), 1, 8)
    ADD("a.key.rcon_par", A(keymem__DOT__rcon_par), 1, 8)
#elif PROT == 2
#define B(x) g_core__DOT__u_b__DOT__##x
    CORE("b.", B)
#endif
    long bits = 0;
    for (auto& x : R) bits += x.bits;
    Result g = run(d, w, -1, nullptr, 0);
    if (g.block != CORRECT || g.sw_now != CORRECT || g.sw_fixed != CORRECT) { printf("FAULT_FREE_FAIL prot=%d commit=%d\n", prot, commit); return 1; }
    printf("ifp=%d prot=%d commit=%d workload=%d bits=%ld key_load=%ld key_expand=%ld block_load=%ld encrypt=%ld read=%ld end=%ld\n", IFP, prot, commit, wl, bits,
           g.phase_end[0], g.phase_end[1], g.phase_end[2], g.phase_end[3], g.phase_end[4], g.end);
    if (std::string(argv[4]) == "selftest") {
        for (auto& x : R) if (x.n == "a.enc.block_w0_reg") return selftest(d, w, g, R, x.p, prot);
        return 2;
    }
    FILE* csv = fopen(argv[4], "w");
    if (!csv) return 2;
    fprintf(csv, "cfg,workload,mode,register,bits,gate5_target,phase,block,sw_now,sw_fixed,count\n");
    for (auto& x : R) {
        std::map<std::tuple<int, int, int, int>, long> n;
        for (int b = 0; b < x.bits; b++) {
            int el = b / x.stride, bi = b % x.stride, by = x.stride < 8 ? el : el * (x.stride / 8) + bi / 8;
            for (long cy = 0; cy < g.phase_end[READ]; cy++) {
                int ph = 0;
                while (cy >= g.phase_end[ph]) ph++;
                Result o = run(d, w, cy, x.p + by, uint8_t(1 << (bi % 8)));
                n[{ph, o.block, o.sw_now, o.sw_fixed}]++;
            }
        }
        for (auto& [k, v] : n)
            fprintf(csv, "%d,%d,%s,%s,%d,0,%s,%s,%s,%s,%ld\n", prot, wl, (std::string(commit ? "commit" : "live") + (IFP ? "_if" : "")).c_str(), x.n.c_str(), x.bits, PHASE[std::get<0>(k)],
                    OUTCOME[std::get<1>(k)], OUTCOME[std::get<2>(k)], OUTCOME[std::get<3>(k)], v);
    }
    fclose(csv);
    printf("SWAES_FI_DONE prot=%d commit=%d workload=%d\n", prot, commit, wl);
    return 0;
}
