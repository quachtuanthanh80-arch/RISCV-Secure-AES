/* File: sw/src/aes256_hw.c
 * Bare-metal volatile MMIO driver for the AES-256 AXI4-Lite accelerator.
 */

#include "aes256_hw.h"

void aes256_hw_load_key(const uint32_t key[8]) {
    *AES256_KEY(0) = key[0];
    *AES256_KEY(1) = key[1];
    *AES256_KEY(2) = key[2];
    *AES256_KEY(3) = key[3];
    *AES256_KEY(4) = key[4];
    *AES256_KEY(5) = key[5];
    *AES256_KEY(6) = key[6];
    *AES256_KEY(7) = key[7];
}

uint32_t aes256_hw_encrypt_block(const uint32_t pt[4], uint32_t ct[4]) {
    uint32_t status;

    *AES256_DIN(0) = pt[0];
    *AES256_DIN(1) = pt[1];
    *AES256_DIN(2) = pt[2];
    *AES256_DIN(3) = pt[3];

    *AES256_CTRL = AES_CTRL_START | AES_CTRL_IRQ_EN | AES_CTRL_RETRY_EN;

    do {
        status = *AES256_STATUS;
    } while ((status & AES_STAT_BUSY) != 0U || (status & AES_STAT_DONE) == 0U);

    ct[0] = *AES256_DOUT(0);
    ct[1] = *AES256_DOUT(1);
    ct[2] = *AES256_DOUT(2);
    ct[3] = *AES256_DOUT(3);

    return status;
}

uint32_t aes256_hw_encrypt_cold(const uint32_t key[8], const uint32_t pt[4], uint32_t ct[4]) {
    aes256_hw_load_key(key);
    return aes256_hw_encrypt_block(pt, ct);
}
