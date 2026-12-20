/* File: sw/src/aes256_hw.h
 * MMIO register map and bare-metal driver API for aes256_axi (0x8000_0000).
 */

#ifndef AES256_HW_H
#define AES256_HW_H

#include <stdint.h>

#define AES256_BASE       0x80000000U
#define AES256_KEY(i)     ((volatile uint32_t *)(AES256_BASE + 0x00U + ((uint32_t)(i) << 2)))
#define AES256_DIN(i)     ((volatile uint32_t *)(AES256_BASE + 0x20U + ((uint32_t)(i) << 2)))
#define AES256_DOUT(i)    ((volatile uint32_t *)(AES256_BASE + 0x30U + ((uint32_t)(i) << 2)))
#define AES256_CTRL       ((volatile uint32_t *)(AES256_BASE + 0x40U))
#define AES256_STATUS     ((volatile uint32_t *)(AES256_BASE + 0x44U))
#define AES256_VERSION    ((volatile uint32_t *)(AES256_BASE + 0x48U))

#define AES_CTRL_START      (1U << 0)
#define AES_CTRL_SELF_TEST  (1U << 1)
#define AES_CTRL_SW_ZEROIZE (1U << 2)
#define AES_CTRL_IRQ_EN     (1U << 3)
#define AES_CTRL_RETRY_EN   (1U << 4)

#define AES_STAT_BUSY       (1U << 0)
#define AES_STAT_DONE       (1U << 1)
#define AES_STAT_RETRY_OCC  (1U << 2)
#define AES_STAT_FAULT      (1U << 3)

void aes256_hw_load_key(const uint32_t key[8]);
uint32_t aes256_hw_encrypt_block(const uint32_t pt[4], uint32_t ct[4]);
uint32_t aes256_hw_encrypt_cold(const uint32_t key[8], const uint32_t pt[4], uint32_t ct[4]);

#endif
