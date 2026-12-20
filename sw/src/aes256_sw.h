/* File: sw/src/aes256_sw.h
 * Word-only (RV32I lw/sw safe) NIST FIPS 197 AES-256 software baseline API.
 */

#ifndef AES256_SW_H
#define AES256_SW_H

#include <stdint.h>

void aes256_sw_key_expand(const uint32_t key[8], uint32_t rk[60]);
void aes256_sw_encrypt_block(const uint32_t rk[60], const uint32_t pt[4], uint32_t ct[4]);

#endif
