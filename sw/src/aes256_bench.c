/* File: sw/src/aes256_bench.c
 * Gate 2B bare-metal RV32I benchmark comparing HW AES-256 vs SW AES-256.
 */

#include <stdint.h>
#include "aes256_hw.h"
#include "aes256_sw.h"

#define BENCH_MARKER_ADDR  0x00000020U
#define MAILBOX_BASE_ADDR  0x00000040U
#define WARM_BLOCKS        16U

#define BENCH_MARKER  ((volatile uint32_t *)BENCH_MARKER_ADDR)
#define MAILBOX(i)    ((volatile uint32_t *)(MAILBOX_BASE_ADDR + ((uint32_t)(i) << 2)))

static const uint32_t FIPS_KEY[8] = {
    0x00010203U, 0x04050607U, 0x08090a0bU, 0x0c0d0e0fU,
    0x10111213U, 0x14151617U, 0x18191a1bU, 0x1c1d1e1fU
};

static const uint32_t FIPS_PT[4] = {
    0x00112233U, 0x44556677U, 0x8899aabbU, 0xccddeeffU
};

static const uint32_t FIPS_EXP_CT[4] = {
    0x8ea2b7caU, 0x516745bfU, 0xeafc4990U, 0x4b496089U
};

static uint32_t sw_rk[60];

int main(void) {
    uint32_t hw_cold_ct[4];
    uint32_t sw_cold_ct[4];
    uint32_t hw_warm_ct[4];
    uint32_t sw_warm_ct[4];
    uint32_t pt_buf[4];
    uint32_t fail_mask = 0U;
    uint32_t i;

    /* 1. HW Cold single-block: KEY0..7 + DIN0..3 + START + poll DONE + DOUT0..3 */
    *BENCH_MARKER = 0x1001U;
    (void)aes256_hw_encrypt_cold(FIPS_KEY, FIPS_PT, hw_cold_ct);
    *BENCH_MARKER = 0x1002U;

    /* 2. HW Warm multi-block (key already loaded in hardware) */
    *BENCH_MARKER = 0x2001U;
    {
        uint32_t delta = 0U;
        for (i = 0U; i < WARM_BLOCKS; ++i) {
            pt_buf[0] = FIPS_PT[0] + delta;
            pt_buf[1] = FIPS_PT[1] + delta;
            pt_buf[2] = FIPS_PT[2] + delta;
            pt_buf[3] = FIPS_PT[3] + delta;
            (void)aes256_hw_encrypt_block(pt_buf, hw_warm_ct);
            delta += 0x01010101U;
        }
    }
    *BENCH_MARKER = 0x2002U;

    /* 3. SW Cold single-block: key expansion + encrypt */
    *BENCH_MARKER = 0x3001U;
    aes256_sw_key_expand(FIPS_KEY, sw_rk);
    aes256_sw_encrypt_block(sw_rk, FIPS_PT, sw_cold_ct);
    *BENCH_MARKER = 0x3002U;

    /* 4. SW Warm multi-block (round keys already expanded) */
    *BENCH_MARKER = 0x4001U;
    {
        uint32_t delta = 0U;
        for (i = 0U; i < WARM_BLOCKS; ++i) {
            pt_buf[0] = FIPS_PT[0] + delta;
            pt_buf[1] = FIPS_PT[1] + delta;
            pt_buf[2] = FIPS_PT[2] + delta;
            pt_buf[3] = FIPS_PT[3] + delta;
            aes256_sw_encrypt_block(sw_rk, pt_buf, sw_warm_ct);
            delta += 0x01010101U;
        }
    }
    *BENCH_MARKER = 0x4002U;

    /* Verify bit-exact FIPS-197 C.3 match and HW == SW on Warm final block */
    for (i = 0U; i < 4U; ++i) {
        if (hw_cold_ct[i] != FIPS_EXP_CT[i]) fail_mask |= (1U << 0);
        if (sw_cold_ct[i] != FIPS_EXP_CT[i]) fail_mask |= (1U << 1);
        if (hw_warm_ct[i] != sw_warm_ct[i])  fail_mask |= (1U << 2);
    }

    /* Export ciphertexts and status to DMEM mailbox (0x40..0x8F) */
    for (i = 0U; i < 4U; ++i) {
        *MAILBOX(i)      = hw_cold_ct[i];
        *MAILBOX(4U + i) = sw_cold_ct[i];
        *MAILBOX(8U + i) = hw_warm_ct[i];
        *MAILBOX(12U + i)= sw_warm_ct[i];
    }
    *MAILBOX(16U) = fail_mask;
    *MAILBOX(17U) = WARM_BLOCKS;

    if (fail_mask == 0U) {
        *BENCH_MARKER = 0xCAFEBABEU;
    } else {
        *BENCH_MARKER = 0xDEAD0000U | fail_mask;
    }

    return (int)fail_mask;
}
