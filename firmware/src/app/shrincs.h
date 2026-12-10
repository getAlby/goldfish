#pragma once
#include <stddef.h>
#include <stdint.h>

// SHRINCS post-quantum signatures, stateless path only
// (https://github.com/SHRINCS/shrincs-bip, checked against its test vectors
// at commit a3bd21d). Goldfish keeps nothing in flash, so it can't keep the
// signature counter the stateful path needs: every signature here is
// stateless, FIPS 205 SLH-DSA under SHRINCS's own parameter set.
//
// Not wired to any screen yet: the spec is a draft, and no network accepts
// these signatures before a soft fork activates them.

constexpr size_t SHRINCS_SECKEY_LEN = 82;    // sk_seed sk_prf pk_seed sl_root structure(2) sf_root
constexpr size_t SHRINCS_PUBKEY_LEN = 48;    // pk_seed sl_root sf_root
constexpr size_t SHRINCS_SL_SIG_LEN = 5777;  // 0xff, then the SLH-DSA signature
constexpr size_t SHRINCS_MAX_MSG = 64;       // what we sign: a 32-byte sighash
constexpr size_t SHRINCS_MAX_CTX = 255;

// The root of the stateless hypertree's top layer, from sk_seed and pk_seed
// (16 bytes each). About 292,000 SHA-256 compressions.
void shrincs_sl_root(const uint8_t *sk_seed, const uint8_t *pk_seed, uint8_t *sl_root);

// Signs msg (at most SHRINCS_MAX_MSG bytes) under context ctx, statelessly
// and deterministically, into sig (SHRINCS_SL_SIG_LEN bytes). The signature
// is checked before it's handed out; false (and sig zeroed) if it doesn't
// verify. About 1.7 million SHA-256 compressions.
bool shrincs_sign(const uint8_t *seckey, const uint8_t *msg, size_t msg_len, const uint8_t *ctx, size_t ctx_len,
                  uint8_t *sig);

// Checks a stateless signature (SHRINCS_SL_SIG_LEN bytes) against a public key.
bool shrincs_verify(const uint8_t *pubkey, const uint8_t *msg, size_t msg_len, const uint8_t *ctx, size_t ctx_len,
                    const uint8_t *sig, size_t sig_len);

// Hashes n_blocks 64-byte blocks, already padded, from the SHA-256 IV into
// out (32 bytes). The board does it on its SHA-256 accelerator; elsewhere (a
// weak default in shrincs.cpp) it returns false and signing stays in software.
extern "C" bool platform_sha256_blocks(const uint8_t *blocks, size_t n_blocks, uint8_t *out);

// Exposed for tests: whether signing uses platform_sha256_blocks.
bool shrincs_uses_platform_sha256();
