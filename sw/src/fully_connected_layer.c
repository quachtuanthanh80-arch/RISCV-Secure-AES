
/* Fallback definitions for environments without the standard headers. */
#if defined(__has_include)
#  if __has_include(<stdint.h>)
#    include <stdint.h>
#  else
typedef signed char int8_t;
typedef unsigned char uint8_t;
typedef short int16_t;
typedef unsigned short uint16_t;
typedef int int32_t;
typedef unsigned int uint32_t;
#  endif
#  if __has_include(<stddef.h>)
#    include <stddef.h>
#  else
typedef unsigned long long size_t;
#  endif
#  if __has_include(<stdbool.h>)
#    include <stdbool.h>
#  else
typedef int bool;
#    define true 1
#    define false 0
#  endif
#else
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#endif

/* --------------------------------------------------------------
 *  MMIO base and register offsets (must match the top‑module)
 * -------------------------------------------------------------- */
#define MAC_BASE        0x80000000U
#define MAC_A_REG       ((volatile int32_t *)(MAC_BASE + 0x00))
#define MAC_B_REG       ((volatile int32_t *)(MAC_BASE + 0x04))
#define MAC_C_REG       ((volatile int32_t *)(MAC_BASE + 0x08))
#define MAC_START_REG   ((volatile uint32_t *)(MAC_BASE + 0x0C))
#define MAC_OUT_REG     ((volatile int32_t *)(MAC_BASE + 0x10))
#define MAC_STATUS_REG  ((volatile uint32_t *)(MAC_BASE + 0x14))

#define MAX_MAC_RETRIES 3

/* --------------------------------------------------------------
 *  Compute one FC layer with in-flight Modulo-3 residue verification.
 *
 *  Parameters
 *      weights        – pointer to the signed weight vector (int8_t[])
 *      activations    – pointer to the signed activation vector (int8_t[])
 *      n              – number of multiply‑accumulate operations (size of vectors)
 *      result         – pointer where the 32‑bit accumulated result will be stored
 *      residue_fault  – pointer to flag set to true if mathematical residue differs
 *
 *  Returns 0 on success, non‑zero on error (e.g., persistent MAC fault).
 * -------------------------------------------------------------- */
int fc_layer_compute_verified(const int8_t *weights,
                             const int8_t *activations,
                             size_t n,
                             int32_t *result,
                             bool *residue_fault)
{
    int32_t acc = 0;                     // 32-bit signed accumulator (C term)
    int32_t expected_res = 0;

    if (residue_fault) {
        *residue_fault = false;
    }

    if (!weights || !activations || !result) {
        return -1;
    }

    for (size_t i = 0; i < n; ++i) {
        /* ------------------------------------------------------
         *  1) Load the next signed weight and activation.
         * ------------------------------------------------------ */
        int8_t w = weights[i];
        int8_t a = activations[i];

        // Track mathematical Modulo-3 residue across ring Z_3
        int32_t w_res = ((int32_t)w % 3 + 3) % 3;
        int32_t a_res = ((int32_t)a % 3 + 3) % 3;
        expected_res = (expected_res + (w_res * a_res)) % 3;

        int retry = 0;
        bool step_done = false;

        while (retry <= MAX_MAC_RETRIES) {
            /* --------------------------------------------------
             *  2) Program the MAC registers for this operation:
             *        A = weight     (signed INT8 in 32-bit sign extension)
             *        B = activation (signed INT8 in 32-bit sign extension)
             *        C = current accumulator (signed INT32)
             * -------------------------------------------------- */
            *MAC_A_REG = (int32_t)w;
            *MAC_B_REG = (int32_t)a;
            *MAC_C_REG = acc;

            /* --------------------------------------------------
             *  3) Fire the MAC (one‑cycle start pulse)
             * -------------------------------------------------- */
            *MAC_START_REG = 0x01U;

            /* --------------------------------------------------
             *  4) Wait for the MAC to finish with bounded timeout.
             *     Status register bit-1 (valid) becomes 1 when the
             *     computation is done. Bit-0 (fault) indicates error.
             * -------------------------------------------------- */
            uint32_t status = 0;
            uint32_t timeout = 10000;
            while (timeout > 0) {
                status = *MAC_STATUS_REG;
                if (status & 0x03U) {
                    break;
                }
                timeout--;
            }

            if (timeout == 0) {
                /* Hardware/bus timeout: abort layer computation */
                return -1;
            }

            if (status & 0x01U) {
                /* ----------------------------------------------
                 *  Hardware fault detected!
                 *  1. Clear sticky fault flag by writing 1 to bit 0 (W1C).
                 *  2. Read restored checkpoint from MAC_OUT_REG (shadow_accumulator).
                 *  3. Retry single MAC step up to MAX_MAC_RETRIES times.
                 * ---------------------------------------------- */
                *MAC_STATUS_REG = 0x01U;
                acc = *MAC_OUT_REG;

                retry++;
                if (retry > MAX_MAC_RETRIES) {
                    /* Exceeded maximum retries for single step: abort layer */
                    return -1;
                }
                /* Re-execute the failed MAC step */
                continue;
            }

            /* --------------------------------------------------
             *  5) Read the 32-bit sign-extended result from MAC_OUT_REG.
             * -------------------------------------------------- */
            acc = *MAC_OUT_REG;
            step_done = true;
            break;
        }

        if (!step_done) {
            return -1;
        }

        *result = acc;
    }

    // End-of-layer Modulo-3 residue cross-check
    int32_t hw_res = (acc % 3 + 3) % 3;
    if (hw_res != expected_res) {
        if (residue_fault) {
            *residue_fault = true;
        }
    }

    return 0;   // success
}

int fc_layer_compute(const int8_t *weights,
                     const int8_t *activations,
                     size_t n,
                     int32_t *result)
{
    return fc_layer_compute_verified(weights, activations, n, result, (bool *)0);
}