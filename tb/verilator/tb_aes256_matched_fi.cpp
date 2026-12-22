// tb_aes256_matched_fi.cpp
// One flip-flop fault list judged at three points: the core output, the current driver and a driver that re-reads after a retry.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <random>
#include <string>
#include <tuple>
#include <vector>
#include "Vaes256_axi.h"
#include "Vaes256_axi___024root.h"
#include "verilated.h"

struct Reg { const char* n; uint8_t* p; int bits; int stride; bool inFI; };
enum Outcome { CORRECT, RECOVERED, DETECTED, SILENT_WRONG, SILENT_ZERO, SILENT_MIXED, HANG, N_OUTCOMES };
static const char* OUTCOME[N_OUTCOMES] = {"correct", "recovered", "detected", "silent_wrong", "silent_zero", "silent_mixed", "hang"};
enum Phase { LOAD, ENCRYPT, READ, TAIL };
static const char* PHASE[] = {"load", "encrypt", "read", "tail"};
static const char* MODE[] = {"AW_with_W", "W_before_AW", "AW_before_W"};
static const uint32_t BASE = 0x80000000u, S_BUSY = 1, S_DONE = 2, S_RETRY = 4, S_ALERT = 8;
static const int MAX_POLLS = 40, MAX_WAIT = 60;

// Reference AES-256, used to tell a wrong core from a correct core that was given wrong inputs.
struct Aes {
    uint8_t sb[256];
    static uint8_t mul2(uint8_t x) { return uint8_t((x << 1) ^ ((x >> 7) * 0x1b)); }
    Aes() {
        uint8_t p = 1, q = 1;
        do {
            p = uint8_t(p ^ mul2(p));
            q ^= uint8_t(q << 1); q ^= uint8_t(q << 2); q ^= uint8_t(q << 4);
            if (q & 0x80) q ^= 0x09;
            auto rot = [&](int n) { return uint8_t((q << n) | (q >> (8 - n))); };
            sb[p] = uint8_t(q ^ rot(1) ^ rot(2) ^ rot(3) ^ rot(4) ^ 0x63);
        } while (p != 1);
        sb[0] = 0x63;
    }
    uint32_t sub(uint32_t w) const {
        return uint32_t(sb[w >> 24]) << 24 | uint32_t(sb[(w >> 16) & 255]) << 16 | uint32_t(sb[(w >> 8) & 255]) << 8 | sb[w & 255];
    }
    void enc(const uint32_t* k, const uint32_t* in, uint32_t* out) const {
        uint32_t w[60];
        uint8_t rc = 1;
        for (int i = 0; i < 60; i++) {
            if (i < 8) { w[i] = k[i]; continue; }
            uint32_t t = w[i - 1];
            if (i % 8 == 0) { t = sub(t << 8 | t >> 24) ^ uint32_t(rc) << 24; rc = mul2(rc); }
            else if (i % 8 == 4) t = sub(t);
            w[i] = w[i - 8] ^ t;
        }
        uint8_t s[16], t[16];
        auto add = [&](int r) { for (int i = 0; i < 16; i++) s[i] ^= uint8_t(w[4 * r + i / 4] >> (24 - 8 * (i % 4))); };
        for (int i = 0; i < 16; i++) s[i] = uint8_t(in[i / 4] >> (24 - 8 * (i % 4)));
        add(0);
        for (int r = 1; r <= 14; r++) {
            for (int c = 0; c < 4; c++) for (int j = 0; j < 4; j++) t[4 * c + j] = sb[s[4 * ((c + j) % 4) + j]];
            for (int c = 0; c < 4; c++) {
                uint8_t* a = t + 4 * c;
                uint8_t all = uint8_t(a[0] ^ a[1] ^ a[2] ^ a[3]);
                for (int j = 0; j < 4; j++) s[4 * c + j] = r == 14 ? a[j] : uint8_t(a[j] ^ all ^ mul2(uint8_t(a[j] ^ a[(j + 1) % 4])));
            }
            add(r);
        }
        for (int i = 0; i < 4; i++) out[i] = uint32_t(s[4 * i]) << 24 | uint32_t(s[4 * i + 1]) << 16 | uint32_t(s[4 * i + 2]) << 8 | s[4 * i + 3];
    }
};

struct Work { uint32_t k[8], p[4], c[4]; };
struct Result { Outcome block, block_late, block_inputs, sw_now, sw_fixed; long busy_at, done_at, read_end, end; };

struct Bench {
    Vaes256_axi* d;
    Vaes256_axi___024root* r;
    int mode = 0;
    long cyc = 0, inj = -1;
    uint8_t* ip = nullptr;
    uint8_t im = 0;
    bool hung = false, irq = false, armed = false, was_busy = false, snap = false;
    long busy_at = -1, done_at = -1;
    uint32_t sdout[4] = {}, ldout[4] = {}, rk[8] = {}, rp[4] = {}, pk[8] = {}, pp[4] = {};
    bool sretry = false, salert = false, late = false, lretry = false, lalert = false;
    int stable = 0;

#define CORE(x) r->aes256_axi__DOT__u_aes_core__DOT__##x
#define AXI(x) r->aes256_axi__DOT__##x
    void tick() {
        d->aclk = 0; d->eval(); d->aclk = 1; d->eval();
        if (cyc == inj) { *ip ^= im; d->eval(); }
        cyc++;
        irq |= d->irq != 0;
        bool busy = CORE(busy_q);
        if (busy && !was_busy) {
            busy_at = cyc;
            if (!snap) { memcpy(rk, pk, sizeof rk); memcpy(rp, pp, sizeof rp); }
        }
        was_busy = busy;
        // Values the next clock edge will load into the core.
        for (int i = 0; i < 8; i++) pk[i] = AXI(key_regs)[i];
        for (int i = 0; i < 4; i++) pp[i] = AXI(din_regs)[i];
        if (armed && !snap && ((CORE(done_q) && !busy) || CORE(fault_alert_q))) {
            snap = true;
            done_at = cyc;
            for (int i = 0; i < 4; i++) sdout[i] = CORE(dout_o)[3 - i];
            sretry = CORE(retry_occurred_q);
            salert = CORE(fault_alert_q);
        }
        stable = armed && ((CORE(done_q) && !busy) || CORE(fault_alert_q)) ? stable + 1 : 0;
        if (!late && stable == 3) {
            late = true;
            for (int i = 0; i < 4; i++) ldout[i] = CORE(dout_o)[3 - i];
            lretry = CORE(retry_occurred_q);
            lalert = CORE(fault_alert_q);
        }
    }
    void wr(uint32_t a, uint32_t v, bool start = false) {
        if (hung) return;
        bool aw = false, w = false;
        int g = 0, n = 0;
        d->s_axi_awaddr = a; d->s_axi_wdata = v; d->s_axi_wstrb = 15; d->s_axi_bready = 1;
        d->s_axi_wvalid = mode != 2; d->s_axi_awvalid = mode != 1; d->eval();
        while (!(aw && w)) {
            bool af = d->s_axi_awvalid && d->s_axi_awready, wf = d->s_axi_wvalid && d->s_axi_wready;
            if (start && (aw || af) && (w || wf)) armed = true;
            tick();
            if (af) { aw = true; d->s_axi_awvalid = 0; d->s_axi_awaddr = 0; }
            if (wf) { w = true; d->s_axi_wvalid = 0; d->s_axi_wdata = 0; }
            if (mode == 1 && !aw && ++n >= 2) d->s_axi_awvalid = 1;
            if (mode == 2 && !w && ++n >= 2) d->s_axi_wvalid = 1;
            d->eval();
            if (++g > MAX_WAIT) { hung = true; return; }
        }
        for (g = 0; !d->s_axi_bvalid;) { tick(); if (++g > MAX_WAIT) { hung = true; return; } }
        tick();
        d->s_axi_bready = 0;
    }
    uint32_t rd(uint32_t a) {
        if (hung) return 0;
        int g = 0;
        d->s_axi_araddr = a; d->s_axi_arvalid = 1; d->s_axi_rready = 1; d->eval();
        while (!d->s_axi_arready) { tick(); if (++g > MAX_WAIT) { hung = true; return 0; } }
        tick();
        d->s_axi_arvalid = 0; d->eval();
        for (g = 0; !d->s_axi_rvalid;) { tick(); if (++g > MAX_WAIT) { hung = true; return 0; } }
        uint32_t v = d->s_axi_rdata;
        tick();
        d->s_axi_rready = 0;
        return v;
    }
    uint32_t wait_done() {
        for (int i = 0; i < MAX_POLLS && !hung; i++) {
            uint32_t s = rd(BASE + 0x44);
            if ((s & S_DONE) && !(s & S_BUSY)) return s;
        }
        hung = true;
        return 0;
    }
    void read_dout(uint32_t* q) { for (int i = 0; i < 4; i++) q[i] = rd(BASE + 0x30 + 4 * i); }
};

static Outcome judge(const uint32_t* got, const uint32_t* want, bool hang, bool alert, bool retry) {
    if (alert) return DETECTED;
    if (hang) return HANG;
    int good = 0, zero = 0;
    for (int i = 0; i < 4; i++) { good += got[i] == want[i]; zero += got[i] == 0; }
    if (good == 4) return retry ? RECOVERED : CORRECT;
    if (zero == 4) return SILENT_ZERO;
    return good ? SILENT_MIXED : SILENT_WRONG;
}

static Result run(Vaes256_axi* d, const Aes& aes, const Work& w, int mode, long inj, uint8_t* p, uint8_t m) {
    Bench t;
    t.d = d; t.r = d->rootp; t.mode = mode;
    d->aresetn = 0;
    d->s_axi_awvalid = d->s_axi_wvalid = d->s_axi_arvalid = d->s_axi_bready = d->s_axi_rready = 0;
    for (int i = 0; i < 3; i++) t.tick();
    d->aresetn = 1;
    t.tick();
    t.irq = false; t.cyc = 0; t.inj = inj; t.ip = p; t.im = m; t.was_busy = false; t.busy_at = -1;
    for (int i = 0; i < 8; i++) t.wr(BASE + 4 * i, w.k[i]);
    for (int i = 0; i < 4; i++) t.wr(BASE + 0x20 + 4 * i, w.p[i]);
    t.wr(BASE + 0x40, 0x19, true);
    Result out;
    uint32_t q[4] = {}, st = t.wait_done();
    t.read_dout(q);
    out.read_end = t.cyc;
    out.busy_at = t.busy_at;
    out.done_at = t.done_at;
    out.sw_now = judge(q, w.c, t.hung, t.irq || (st & S_ALERT), st & S_RETRY);
    for (int i = 0; i < 3 && !t.hung; i++) {
        uint32_t s = t.rd(BASE + 0x44);
        bool same = (s & S_DONE) && !(s & S_BUSY) && !((s ^ st) & S_RETRY);
        if (same || (s & S_ALERT)) { st |= s & S_ALERT; break; }
        st = t.wait_done();
        t.read_dout(q);
    }
    out.sw_fixed = judge(q, w.c, t.hung, t.irq || (st & S_ALERT), st & S_RETRY);
    out.block = judge(t.sdout, w.c, !t.snap, t.snap && t.salert, t.sretry);
    out.block_late = judge(t.ldout, w.c, !t.late, t.late && t.lalert, t.lretry);
    uint32_t c[4];
    aes.enc(t.rk, t.rp, c);
    out.block_inputs = judge(t.sdout, c, !t.snap, t.snap && t.salert, t.sretry);
    out.end = t.cyc;
    return out;
}

int main(int argc, char** argv) {
    if (argc < 4) { printf("usage: %s <cfg> <workload 0-7> <out.csv>\n", argv[0]); return 2; }
    int cfg = atoi(argv[1]), wl = atoi(argv[2]);
    Aes aes;
    Work w;
    std::mt19937 rng(20261222u + uint32_t(wl));
    for (int i = 0; i < 12; i++) {
        uint32_t fips = i < 8 ? 0x00010203u + 0x04040404u * uint32_t(i) : 0x00112233u + 0x44444444u * uint32_t(i - 8);
        uint32_t v = wl == 0 ? fips : wl == 1 ? 0u : wl == 2 ? 0xffffffffu : uint32_t(rng());
        (i < 8 ? w.k[i] : w.p[i - 8]) = v;
    }
    aes.enc(w.k, w.p, w.c);
    if (wl == 0 && (w.c[0] != 0x8ea2b7ca || w.c[3] != 0x4b496089)) { printf("REFERENCE_AES_FAIL\n"); return 1; }
    VerilatedContext ctx;
    Vaes256_axi* d = new Vaes256_axi(&ctx);
    auto* r = d->rootp;
    std::vector<Reg> R;
#define A(x) (uint8_t*)&r->aes256_axi__DOT__##x
#define U(x) (uint8_t*)&r->aes256_axi__DOT__u_aes_core__DOT__##x
 for(auto&e:std::vector<Reg>{
 {"axi.key_regs",A(key_regs),256,32,true},{"axi.din_regs",A(din_regs),128,32,true},{"axi.dout_regs",A(dout_regs),128,32,false},
 {"axi.key_parity_regs",A(key_parity_regs),32,4,false},{"axi.din_parity_regs",A(din_parity_regs),16,4,false},{"axi.dout_parity_regs",A(dout_parity_regs),16,4,false},
 {"axi.awaddr_q",A(awaddr_q),32,32,false},{"axi.wdata_q",A(wdata_q),32,32,false},{"axi.wstrb_q",A(wstrb_q),4,4,false},{"axi.rdata_q",A(rdata_q),32,32,false},
 {"axi.aw_latched_q",A(aw_latched_q),1,1,false},{"axi.w_latched_q",A(w_latched_q),1,1,false},{"axi.bvalid_q",A(bvalid_q),1,1,false},{"axi.bresp_q",A(bresp_q),2,2,false},
 {"axi.rvalid_q",A(rvalid_q),1,1,false},{"axi.rresp_q",A(rresp_q),2,2,false},{"axi.start_pulse_q",A(start_pulse_q),1,1,false},{"axi.self_test_pulse_q",A(self_test_pulse_q),1,1,false},
 {"axi.sw_zeroize_pulse_q",A(sw_zeroize_pulse_q),1,1,false},{"axi.irq_en_q",A(irq_en_q),1,1,false},{"axi.retry_en_q",A(retry_en_q),1,1,false},
 {"axi.key_written_mask_q",A(key_written_mask_q),8,8,false},{"axi.key_reloaded_q",A(key_reloaded_q),1,1,false},{"axi.dout_valid_buf_q",A(dout_valid_buf_q),1,1,false},
 {"core.state_reg",U(state_reg),128,32,true},{"core.ks_reg",U(ks_reg),256,32,true},{"core.dout_reg",U(dout_reg),128,32,true},
 {"core.fsm_state_q",U(fsm_state_q),4,4,true},{"core.round_cnt_q",U(round_cnt_q),4,4,true},
 {"core.busy_q",U(busy_q),1,1,false},{"core.done_q",U(done_q),1,1,false},{"core.retry_active_q",U(retry_active_q),1,1,false},{"core.retry_occurred_q",U(retry_occurred_q),1,1,false},
 {"core.session_retry_used_q",U(session_retry_used_q),1,1,false},{"core.fault_alert_q",U(fault_alert_q),1,1,false},{"core.zeroized_q",U(zeroized_q),1,1,false},
 {"core.self_test_pass_q",U(self_test_pass_q),1,1,false},{"core.self_test_fail_q",U(self_test_fail_q),1,1,false},{"core.fault_count_q",U(fault_count_q),4,4,false},
 {"core.parity_fault_flag_q",U(parity_fault_flag_q),1,1,false},{"core.fsm_fault_flag_q",U(fsm_fault_flag_q),1,1,false},{"core.dmr_fault_flag_q",U(dmr_fault_flag_q),1,1,false},
 {"core.st_active_q",U(st_active_q),1,1,false},{"core.st_par1_ok_q",U(st_par1_ok_q),1,1,false},{"core.st_par2_ok_q",U(st_par2_ok_q),1,1,false},{"core.st_fsm_ok_q",U(st_fsm_ok_q),1,1,false},{"core.st_rcnt_ok_q",U(st_rcnt_ok_q),1,1,false}})R.push_back(e);
 if(cfg){R.push_back({"core.fsm_state_n_q",U(fsm_state_n_q),4,4,false});R.push_back({"core.round_cnt_n_q",U(round_cnt_n_q),4,4,false});}
 if(cfg==1){R.push_back({"core.state_p_reg",U(state_p_reg),16,16,false});R.push_back({"core.ks_p_reg",U(ks_p_reg),32,32,false});R.push_back({"core.dout_p_reg",U(dout_p_reg),16,16,false});}
 if(cfg==2){R.push_back({"axi.key_parity_odd_regs",A(key_parity_odd_regs),32,4,false});R.push_back({"axi.din_parity_odd_regs",A(din_parity_odd_regs),16,4,false});
  R.push_back({"core.state_b_reg",U(state_b_reg),128,32,false});R.push_back({"core.ks_b_reg",U(ks_b_reg),256,32,false});R.push_back({"core.dout_b_reg",U(dout_b_reg),128,32,false});}
    FILE* csv = fopen(argv[3], "w");
    if (!csv) return 2;
    fprintf(csv, "cfg,workload,mode,register,bits,gate5_target,phase,block,block_late,block_inputs,sw_now,sw_fixed,count\n");
    for (int mode = 0; mode < 3; mode++) {
        Result g = run(d, aes, w, mode, -1, nullptr, 0);
        if (g.block != CORRECT || g.block_late != CORRECT || g.block_inputs != CORRECT || g.sw_now != CORRECT || g.sw_fixed != CORRECT) { printf("FAULT_FREE_FAIL mode=%s\n", MODE[mode]); return 1; }
        printf("cfg=%d workload=%d mode=%s busy_at=%ld done_at=%ld read_end=%ld end=%ld\n", cfg, wl, MODE[mode], g.busy_at, g.done_at, g.read_end, g.end);
        for (auto& x : R) {
            std::map<std::tuple<int, int, int, int, int, int>, long> n;
            for (int b = 0; b < x.bits; b++) {
                int el = b / x.stride, bi = b % x.stride, by = x.stride < 8 ? el : el * (x.stride / 8) + bi / 8;
                for (long cy = 0; cy < g.end; cy++) {
                    int ph = cy < g.busy_at ? LOAD : cy < g.done_at ? ENCRYPT : cy < g.read_end ? READ : TAIL;
                    Result o = run(d, aes, w, mode, cy, x.p + by, uint8_t(1 << (bi % 8)));
                    n[{ph, o.block, o.block_late, o.block_inputs, o.sw_now, o.sw_fixed}]++;
                }
            }
            for (auto& [k, v] : n)
                fprintf(csv, "%d,%d,%s,%s,%d,%d,%s,%s,%s,%s,%s,%s,%ld\n", cfg, wl, MODE[mode], x.n, x.bits, int(x.inFI), PHASE[std::get<0>(k)],
                        OUTCOME[std::get<1>(k)], OUTCOME[std::get<2>(k)], OUTCOME[std::get<3>(k)], OUTCOME[std::get<4>(k)], OUTCOME[std::get<5>(k)], v);
        }
    }
    fclose(csv);
    printf("MATCHED_FI_DONE cfg=%d workload=%d\n", cfg, wl);
    return 0;
}
