/*
 * neural_inference.c
 * =============================================================================
 * Bare-metal RV32I C Firmware executing End-to-End Neural Network Inference
 * accelerated by the Secure MAC (Modulo-3 CED + Rollback) IP via AXI4-Lite/MMIO.
 *
 * Model: Multi-Layer Perceptron (MLP) for Optical Digits Classification
 * Architecture: 64 inputs (8x8) -> 16 hidden (ReLU) -> 10 outputs (Argmax)
 * Quantization: Symmetric INT8 weights & activations, INT16 bias & accumulator
 * =============================================================================
 */

#include <stdint.h>
#include <stdbool.h>
#include "model_weights.h"

/* --------------------------------------------------------------------------
 * MMIO Register Map for Secure MAC IP (Base: 0x80000000)
 * -------------------------------------------------------------------------- */
#define MAC_BASE        0x80000000U
#define MAC_A_REG       ((volatile int32_t *)(MAC_BASE + 0x00))
#define MAC_B_REG       ((volatile int32_t *)(MAC_BASE + 0x04))
#define MAC_C_REG       ((volatile int32_t *)(MAC_BASE + 0x08))
#define MAC_START_REG   ((volatile uint32_t *)(MAC_BASE + 0x0C))
#define MAC_OUT_REG     ((volatile int32_t *)(MAC_BASE + 0x10))
#define MAC_STATUS_REG  ((volatile uint32_t *)(MAC_BASE + 0x14))

/* Data Memory Result Mailbox (in DMEM RAM, relocated to avoid trap vector CSR_MTVEC at 0x40) */
#define RESULT_BASE     ((volatile int32_t *)0x00000100U)

/* --------------------------------------------------------------------------
 * Modulo-3 Tensor Signature Verification & Security Status Codes (F20)
 * -------------------------------------------------------------------------- */
#define SIG_VERIFY_SUCCESS          0
#define ERR_SIG_MISMATCH_W1       (-1)
#define ERR_SIG_MISMATCH_B1       (-2)
#define ERR_SIG_MISMATCH_W2       (-3)
#define ERR_SIG_MISMATCH_B2       (-4)

#define ADVERSARIAL_SAMPLE_REJECTED   (-2)
#define MODEL_WEIGHTS_TAMPERED        (-1)
#define ERR_INPUT_CORRUPT             (-1)
#define ERR_INPUT_ALL_ZERO            (-2)

/* --------------------------------------------------------------------------
 * Input Squeezing and Softmax Margin Guard Parameters (F21)
 * -------------------------------------------------------------------------- */
#define INPUT_NOISE_FLOOR_THRESH    14    /* Theta_floor = 14: strips low-intensity background noise */
#define CONFIDENCE_MARGIN_THRESHOLD 250   /* Delta L = Top-1 - Top-2 < 250 flags boundary perturbation */

typedef struct {
    int     predicted_class;
    int16_t top1_logit;
    int16_t top2_logit;
    int16_t margin;
    bool    adversarial_alert;
    bool    residue_fault;
} inference_result_t;

/* --------------------------------------------------------------------------
 * Boot-Time Model Weight & Bias Integrity Self-Check (Milestone 2: F20):
 *   Computes Modulo-3 tensor residue signatures for W1, B1, W2, B2 in Z_3
 *   and compares against pre-computed golden signatures.
 *   Provides 100% mathematical guarantee of detecting any single bit-flip.
 * -------------------------------------------------------------------------- */
int verify_model_weights_mod3(void) {
    // 1. Verify Layer 1 Weights (16 neurons, 64 inputs)
    for (int h = 0; h < NN_NUM_HIDDEN; ++h) {
        int32_t sum = 0;
        for (int i = 0; i < NN_NUM_INPUTS; ++i) {
            sum += (int32_t)NN_W1[h][i];
        }
        int32_t mod = (sum % 3 + 3) % 3;
        if (mod != (int32_t)NN_W1_MOD3_SIG[h]) {
            return ERR_SIG_MISMATCH_W1;
        }
    }

    // 2. Verify Layer 1 Biases (16 values)
    for (int h = 0; h < NN_NUM_HIDDEN; ++h) {
        int32_t mod = ((int32_t)NN_B1[h] % 3 + 3) % 3;
        if (mod != (int32_t)NN_B1_MOD3_SIG[h]) {
            return ERR_SIG_MISMATCH_B1;
        }
    }

    // 3. Verify Layer 2 Weights (10 classes, 16 inputs)
    for (int c = 0; c < NN_NUM_CLASSES; ++c) {
        int32_t sum = 0;
        for (int h = 0; h < NN_NUM_HIDDEN; ++h) {
            sum += (int32_t)NN_W2[c][h];
        }
        int32_t mod = (sum % 3 + 3) % 3;
        if (mod != (int32_t)NN_W2_MOD3_SIG[c]) {
            return ERR_SIG_MISMATCH_W2;
        }
    }

    // 4. Verify Layer 2 Biases (10 values)
    for (int c = 0; c < NN_NUM_CLASSES; ++c) {
        int32_t mod = ((int32_t)NN_B2[c] % 3 + 3) % 3;
        if (mod != (int32_t)NN_B2_MOD3_SIG[c]) {
            return ERR_SIG_MISMATCH_B2;
        }
    }

    return SIG_VERIFY_SUCCESS;
}

/* --------------------------------------------------------------------------
 * Perform Dot-Product Accumulation with In-Flight Residue Cross-Checking:
 *   out = initial_bias + Sum_{i=0..n-1} (w[i] * a[i])
 *   Tracks in-flight mathematical residue over ring Z_3 and compares with
 *   final hardware accumulator residue.
 * -------------------------------------------------------------------------- */
static int16_t mac_dot_product_verified(const int8_t *w, const int8_t *a, int n, int16_t initial_bias, bool *sig_fault) {
    int16_t acc = initial_bias;
    int32_t expected_res = ((int32_t)initial_bias % 3 + 3) % 3;
    const int max_retries = 3;
    if (sig_fault) {
        *sig_fault = false;
    }

    for (int i = 0; i < n; ++i) {
        // Parallel software residue calculation over Z_3
        int32_t w_res = ((int32_t)w[i] % 3 + 3) % 3;
        int32_t a_res = ((int32_t)a[i] % 3 + 3) % 3;
        int32_t prod_res = (w_res * a_res) % 3;
        expected_res = (expected_res + prod_res) % 3;

        int retry = 0;
        while (retry <= max_retries) {
            // Feed operands to Secure MAC
            *MAC_A_REG = (int32_t)w[i];
            *MAC_B_REG = (int32_t)a[i];
            *MAC_C_REG = (int32_t)acc;

            // Trigger execution
            *MAC_START_REG = 0x01U;

            // Status polling loop on MAC_STATUS_REG bit 1 (valid) and bit 0 (fault) with bounded timeout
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
                // Hardware/bus timeout: abort retry loop and preserve current checkpoint
                break;
            }

            if (status & 0x01U) {
                // Hardware fault detected; clear sticky fault flag (W1C)
                *MAC_STATUS_REG = 0x01U;

                // Hardware rolls back to shadow_accumulator (previous valid checkpoint)
                acc = (int16_t)(*MAC_OUT_REG & 0xFFFF);

                retry++;
                if (retry > max_retries) {
                    // Maximum retries reached; keep rolled back checkpoint
                    break;
                }
                // Re-execute current MAC step
                continue;
            }

            // Calculation valid (bit 1 set)
            acc = (int16_t)(*MAC_OUT_REG & 0xFFFF);
            break;
        }
    }

    // In-flight residue cross-check
    int32_t hw_res = ((int32_t)acc % 3 + 3) % 3;
    if (hw_res != expected_res) {
        if (sig_fault) {
            *sig_fault = true;
        }
    }

    return acc;
}

static int16_t mac_dot_product(const int8_t *w, const int8_t *a, int n, int16_t initial_bias) {
    return mac_dot_product_verified(w, a, n, initial_bias, (bool *)0);
}

/* --------------------------------------------------------------------------
 * Dual-Stage Input Sanitizer (Milestone 2: F21):
 *   Stage 1: Noise-floor deadband filtering (theta = 14) to strip
 *            imperceptible background adversarial noise.
 *   Stage 2: 3-bit coarse quantization squeezing ((p + 4) >> 3) << 3 to
 *            collapse high-frequency feature perturbations.
 * -------------------------------------------------------------------------- */
int sanitize_input_image(const int8_t *raw_image, int8_t *sanitized_image) {
    if (!raw_image || !sanitized_image) {
        return ERR_INPUT_CORRUPT;
    }

    bool is_all_zero = true;
    for (int i = 0; i < NN_NUM_INPUTS; ++i) {
        int8_t p = raw_image[i];
        if (p != 0) {
            is_all_zero = false;
        }

        if (p < INPUT_NOISE_FLOOR_THRESH) {
            sanitized_image[i] = 0;
        } else {
            int16_t rounded = ((int16_t)p + 4) >> 3;
            int16_t squeezed = rounded << 3;
            if (squeezed > 127) {
                squeezed = 127;
            }
            sanitized_image[i] = (int8_t)squeezed;
        }
    }

    if (is_all_zero) {
        return ERR_INPUT_ALL_ZERO;
    }

    return 0;
}

/* --------------------------------------------------------------------------
 * End-to-End Guarded Neural Network Forward Pass (Milestone 2: F20 & F21):
 *   1. Input Sanitization (Noise-Floor Deadband + 3-bit Coarse Squeeze)
 *   2. Layer 1 with In-Flight Modulo-3 Residue Tracking
 *   3. Layer 2 with In-Flight Modulo-3 Residue Tracking
 *   4. Single-Pass Top-1/Top-2 Extraction & Confidence Margin Guard (Delta L < 250)
 * -------------------------------------------------------------------------- */
inference_result_t neural_network_predict_guarded(const int8_t *raw_image) {
    int8_t sanitized_image[NN_NUM_INPUTS];
    int8_t hidden_activations[NN_NUM_HIDDEN];
    int16_t logits[NN_NUM_CLASSES];
    inference_result_t res;
    bool layer_sig_fault = false;

    // Stage 1: Dual-Stage Input Sanitization
    int sanitize_status = sanitize_input_image(raw_image, sanitized_image);
    if (sanitize_status != 0) {
        res.predicted_class   = ADVERSARIAL_SAMPLE_REJECTED;
        res.adversarial_alert = true;
        res.top1_logit        = 0;
        res.top2_logit        = 0;
        res.margin            = 0;
        res.residue_fault     = false;
        return res;
    }

    // Stage 2: Layer 1 (64 inputs -> 16 hidden neurons)
    for (int h = 0; h < NN_NUM_HIDDEN; ++h) {
        bool fault = false;
        int16_t acc = mac_dot_product_verified(NN_W1[h], sanitized_image, NN_NUM_INPUTS, NN_B1[h], &fault);
        if (fault) {
            layer_sig_fault = true;
        }

        // Fixed-point scaling: right shift by NN_SHIFT_1
        int16_t scaled = acc >> NN_SHIFT_1;

        // ReLU Activation + clip to signed INT8 [0, 127]
        if (scaled < 0) {
            scaled = 0;
        } else if (scaled > 127) {
            scaled = 127;
        }
        hidden_activations[h] = (int8_t)scaled;
    }

    // Stage 3: Layer 2 (16 hidden -> 10 output classes)
    for (int c = 0; c < NN_NUM_CLASSES; ++c) {
        bool fault = false;
        logits[c] = mac_dot_product_verified(NN_W2[c], hidden_activations, NN_NUM_HIDDEN, NN_B2[c], &fault);
        if (fault) {
            layer_sig_fault = true;
        }
    }

    // Stage 4: Top-1 and Top-2 Logit Extraction in a Single Pass
    int16_t top1_val = -32768;
    int16_t top2_val = -32768;
    int top1_idx = 0;
    int top2_idx = 0;

    for (int c = 0; c < NN_NUM_CLASSES; ++c) {
        if (logits[c] > top1_val) {
            top2_val = top1_val;
            top2_idx = top1_idx;
            top1_val = logits[c];
            top1_idx = c;
        } else if (logits[c] > top2_val) {
            top2_val = logits[c];
            top2_idx = c;
        }
    }

    res.top1_logit        = top1_val;
    res.top2_logit        = top2_val;
    res.margin            = (int16_t)(top1_val - top2_val);
    res.adversarial_alert = (res.margin < CONFIDENCE_MARGIN_THRESHOLD);
    res.residue_fault     = layer_sig_fault;

    if (res.margin < CONFIDENCE_MARGIN_THRESHOLD) {
        res.adversarial_alert = true;
        res.predicted_class   = ADVERSARIAL_SAMPLE_REJECTED; // -2
    } else if (layer_sig_fault) {
        res.predicted_class   = MODEL_WEIGHTS_TAMPERED;      // -1
    } else {
        res.predicted_class   = top1_idx;
    }

    return res;
}

int neural_network_predict(const int8_t *image) {
    if (verify_model_weights_mod3() != SIG_VERIFY_SUCCESS) {
        return MODEL_WEIGHTS_TAMPERED; // -1
    }
    inference_result_t res = neural_network_predict_guarded(image);
    return res.predicted_class;
}

/* --------------------------------------------------------------------------
 * Main Firmware Entry Point:
 *   1. Boot-time Modulo-3 Tensor Signature Verification (F20)
 *   2. Evaluates 10 test samples with Input Squeezing & Margin Guard (F21)
 *   3. Writes predictions and security telemetry to DMEM
 * -------------------------------------------------------------------------- */
int main(void) {
    // 1. Boot-Time Self-Check: Verify Modulo-3 Tensor Signatures (F20)
    int sig_status = verify_model_weights_mod3();
    if (sig_status != SIG_VERIFY_SUCCESS) {
        // Model tampering detected! Write error status to security telemetry
        RESULT_BASE[11] = (int32_t)sig_status;
        while (1) {
            __asm__ volatile ("nop");
        }
    }

    int correct_count = 0;
    int alert_count = 0;

    // 2. Evaluate 10 test samples
    for (int s = 0; s < 10; ++s) {
        inference_result_t res = neural_network_predict_guarded(NN_SAMPLE_IMAGES[s]);
        RESULT_BASE[s] = (int32_t)res.predicted_class;

        if (res.predicted_class == NN_SAMPLE_LABELS[s]) {
            correct_count++;
        }

        if (res.adversarial_alert || res.residue_fault) {
            alert_count++;
        }
    }

    // Write final score: correct_count to RESULT_BASE[10]
    RESULT_BASE[10] = (int32_t)correct_count;

    // Write security telemetry: count of security alerts to RESULT_BASE[11]
    RESULT_BASE[11] = (int32_t)alert_count;

    // Loop forever
    while (1) {
        __asm__ volatile ("nop");
    }

    return 0;
}
