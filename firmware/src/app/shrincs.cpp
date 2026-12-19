#include "shrincs.h"
#include <string.h>
#include "seedqr.h"   // secure_zero
#include "slh_dsa.h"

extern "C" const slh_param_t shrincs_sl, shrincs_sl_hw;   // lib/slhdsa/src/slh_sha2.c

// A stateless signature starts with FXMSS_HEIGHT, which no stateful one does.
static const uint8_t SL_PREFIX = 0xff;

extern "C" __attribute__((weak)) bool platform_sha256_blocks(const uint8_t *, size_t, uint8_t *) {
    return false;
}

// Whether platform_sha256_blocks works, checked once on SHA-256("abc").
bool shrincs_uses_platform_sha256() {
    static int ok = -1;
    if (ok < 0) {
        static const uint8_t ABC[32] = {0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea, 0x41, 0x41, 0x40,
                                        0xde, 0x5d, 0xae, 0x22, 0x23, 0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17,
                                        0x7a, 0x9c, 0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad};
        uint8_t block[64] = {'a', 'b', 'c', 0x80}, out[32];
        block[63] = 24;   // length in bits
        ok = platform_sha256_blocks(block, 1, out) && !memcmp(out, ABC, 32);
    }
    return ok;
}

void shrincs_sl_root(const uint8_t *sk_seed, const uint8_t *pk_seed, uint8_t *sl_root) {
    // The root needs only sk_seed and pk_seed; sk_prf goes into the secret key alone.
    uint8_t sk[64], pk[32], prf[16] = {0};
    slh_keygen_internal(sk, pk, sk_seed, prf, pk_seed, shrincs_uses_platform_sha256() ? &shrincs_sl_hw : &shrincs_sl);
    memcpy(sl_root, pk + 16, 16);
    secure_zero(sk, sizeof(sk));
}

// What SLH-DSA signs: 0x00, len(ctx), ctx, then sf_root and the message
// (sf_root binds a stateless signature to the stateful half of the key).
// Public data, kept out of the stack: signing goes deep and the board's core 0
// stack is 4 KB.
static uint8_t bound[18 + SHRINCS_MAX_CTX + SHRINCS_MAX_MSG];
static size_t bound_message(const uint8_t *sf_root, const uint8_t *msg, size_t msg_len, const uint8_t *ctx,
                            size_t ctx_len, uint8_t *out) {
    out[0] = 0;
    out[1] = uint8_t(ctx_len);
    memcpy(out + 2, ctx, ctx_len);
    memcpy(out + 2 + ctx_len, sf_root, 16);
    memcpy(out + 18 + ctx_len, msg, msg_len);
    return 18 + ctx_len + msg_len;
}

bool shrincs_sign(const uint8_t *seckey, const uint8_t *msg, size_t msg_len, const uint8_t *ctx, size_t ctx_len,
                  uint8_t *sig) {
    memset(sig, 0, SHRINCS_SL_SIG_LEN);
    if (msg_len > SHRINCS_MAX_MSG || ctx_len > SHRINCS_MAX_CTX) return false;
    const uint8_t *pk_seed = seckey + 32, *sl_root = seckey + 48, *sf_root = seckey + 66;
    size_t m_len = bound_message(sf_root, msg, msg_len, ctx, ctx_len, bound);
    // slhdsa-c's secret key: sk_seed sk_prf pk_seed sl_root. Deterministic:
    // pk_seed stands in for the extra randomness, as the spec's opt_rand=None.
    uint8_t sk[64];
    memcpy(sk, seckey, 64);
    const slh_param_t *prm = shrincs_uses_platform_sha256() ? &shrincs_sl_hw : &shrincs_sl;
    sig[0] = SL_PREFIX;
    bool ok = slh_sign_internal(sig + 1, bound, m_len, sk, pk_seed, prm) == SHRINCS_SL_SIG_LEN - 1;
    secure_zero(sk, sizeof(sk));
    // Check it in software, apart from the accelerator that made it: a fault
    // while signing must not hand out a broken signature.
    uint8_t pubkey[SHRINCS_PUBKEY_LEN];
    memcpy(pubkey, pk_seed, 32);
    memcpy(pubkey + 32, sf_root, 16);
    ok = ok && shrincs_verify(pubkey, msg, msg_len, ctx, ctx_len, sig, SHRINCS_SL_SIG_LEN);
    if (!ok) memset(sig, 0, SHRINCS_SL_SIG_LEN);
    return ok;
}

bool shrincs_verify(const uint8_t *pubkey, const uint8_t *msg, size_t msg_len, const uint8_t *ctx, size_t ctx_len,
                    const uint8_t *sig, size_t sig_len) {
    if (sig_len != SHRINCS_SL_SIG_LEN || sig[0] != SL_PREFIX) return false;
    if (msg_len > SHRINCS_MAX_MSG || ctx_len > SHRINCS_MAX_CTX) return false;
    size_t m_len = bound_message(pubkey + 32, msg, msg_len, ctx, ctx_len, bound);
    return slh_verify_internal(bound, m_len, sig + 1, sig_len - 1, pubkey, &shrincs_sl) == 1;   // pk_seed sl_root
}
