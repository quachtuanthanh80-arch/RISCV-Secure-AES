// matched_fi_common.h
// Outcome classes, reference AES-256 and result judge shared by the matched fault-list benches.
#pragma once
#include <cstdint>

enum Outcome { CORRECT, RECOVERED, DETECTED, SILENT_WRONG, SILENT_ZERO, SILENT_MIXED, HANG, N_OUTCOMES };
static const char* OUTCOME[N_OUTCOMES] = {"correct", "recovered", "detected", "silent_wrong", "silent_zero", "silent_mixed", "hang"};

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

static Outcome judge(const uint32_t* got, const uint32_t* want, bool hang, bool alert, bool retry) {
    if (alert) return DETECTED;
    if (hang) return HANG;
    int good = 0, zero = 0;
    for (int i = 0; i < 4; i++) { good += got[i] == want[i]; zero += got[i] == 0; }
    if (good == 4) return retry ? RECOVERED : CORRECT;
    if (zero == 4) return SILENT_ZERO;
    return good ? SILENT_MIXED : SILENT_WRONG;
}
