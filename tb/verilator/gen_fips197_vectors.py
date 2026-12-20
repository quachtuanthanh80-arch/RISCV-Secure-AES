#!/usr/bin/env python3
"""
File: tb/verilator/gen_fips197_vectors.py
Independent AES-256 golden vector generator using Python cryptography (FIPS 197).
"""

import random
import sys
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SEED = 20260320


def aes256_ecb_encrypt(key: bytes, pt: bytes) -> bytes:
    assert len(key) == 32 and len(pt) == 16
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(pt) + enc.finalize()


def flip_bit(data: bytes, bit_pos_from_lsb: int) -> bytes:
    val = int.from_bytes(data, "big") ^ (1 << bit_pos_from_lsb)
    return val.to_bytes(len(data), "big")


def hamming_dist(a: bytes, b: bytes) -> int:
    return sum((x ^ y).bit_count() for x, y in zip(a, b))


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sim_build/phase3/gate2_vectors.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)

    lines = []

    # (a) Official NIST FIPS 197 Appendix C.3 vector
    c3_key = bytes.fromhex("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
    c3_pt = bytes.fromhex("00112233445566778899aabbccddeeff")
    c3_ct = aes256_ecb_encrypt(c3_key, c3_pt)
    expected_c3 = bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
    assert c3_ct == expected_c3, f"FIPS 197 C.3 mismatch: {c3_ct.hex()} != {expected_c3.hex()}"
    lines.append(f"FIPS197_C3 1 {c3_key.hex()} {c3_pt.hex()} {c3_ct.hex()}")

    # (b) 200 random ECB blocks
    for i in range(200):
        k = rng.randbytes(32)
        p = rng.randbytes(16)
        c = aes256_ecb_encrypt(k, p)
        lines.append(f"RANDOM_ECB_{i:03d} 1 {k.hex()} {p.hex()} {c.hex()}")

    # (c) 100-block Monte Carlo chained test
    mc_key = rng.randbytes(32)
    mc_pt = rng.randbytes(16)
    for i in range(100):
        mc_ct = aes256_ecb_encrypt(mc_key, mc_pt)
        lines.append(f"MONTE_CARLO_{i:03d} 1 {mc_key.hex()} {mc_pt.hex()} {mc_ct.hex()}")
        mc_pt = mc_ct
        mc_key = mc_key[16:32] + mc_ct

    # (d) Corner cases: all-0, all-FF, combinations, and 6 single-bit-flip avalanche checks
    corners = [
        ("CORNER_ALL0", b"\x00" * 32, b"\x00" * 16),
        ("CORNER_ALLFF", b"\xff" * 32, b"\xff" * 16),
        ("CORNER_K0_PFF", b"\x00" * 32, b"\xff" * 16),
        ("CORNER_KFF_P0", b"\xff" * 32, b"\x00" * 16),
    ]
    for tag, k, p in corners:
        c = aes256_ecb_encrypt(k, p)
        lines.append(f"{tag} 1 {k.hex()} {p.hex()} {c.hex()}")

    for bpos in (127, 63, 0):
        p_flip = flip_bit(c3_pt, bpos)
        c_flip = aes256_ecb_encrypt(c3_key, p_flip)
        hd = hamming_dist(c3_ct, c_flip)
        assert hd > 0, f"Zero avalanche on PT bit {bpos}"
        lines.append(f"CORNER_AVAL_PT_{bpos} 1 {c3_key.hex()} {p_flip.hex()} {c_flip.hex()}")

    for bpos in (255, 128, 0):
        k_flip = flip_bit(c3_key, bpos)
        c_flip = aes256_ecb_encrypt(k_flip, c3_pt)
        hd = hamming_dist(c3_ct, c_flip)
        assert hd > 0, f"Zero avalanche on KEY bit {bpos}"
        lines.append(f"CORNER_AVAL_KEY_{bpos} 1 {k_flip.hex()} {c3_pt.hex()} {c_flip.hex()}")

    # (e) 16 back-to-back warm blocks sharing the same key
    warm_key = rng.randbytes(32)
    for i in range(16):
        p = rng.randbytes(16)
        c = aes256_ecb_encrypt(warm_key, p)
        reload_flag = 1 if i == 0 else 0
        lines.append(f"B2B_WARM_{i:02d} {reload_flag} {warm_key.hex()} {p.hex()} {c.hex()}")

    # (e2) 8 back-to-back cold blocks with changing keys
    for i in range(8):
        k = rng.randbytes(32)
        p = rng.randbytes(16)
        c = aes256_ecb_encrypt(k, p)
        lines.append(f"B2B_COLD_{i:02d} 1 {k.hex()} {p.hex()} {c.hex()}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated {len(lines)} independent FIPS-197 vectors (seed={SEED}) -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
