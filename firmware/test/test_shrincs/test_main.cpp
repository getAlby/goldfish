// SHRINCS stateless signing against the spec's test vectors.
// Run: pio test -e test -f test_shrincs
#include <unity.h>
#include <stdio.h>
#include <string.h>
#include "../../src/app/shrincs.h"
#include "../fixtures/shrincs_vectors.h"

static size_t unhex(const char *s, uint8_t *out) {
    size_t n = strlen(s) / 2;
    for (size_t i = 0; i < n; i++) sscanf(s + 2 * i, "%2hhx", &out[i]);
    return n;
}

static uint8_t sig[SHRINCS_SL_SIG_LEN], want[SHRINCS_SL_SIG_LEN];

void test_no_accelerator_in_tests() {
    // The weak default: everything below runs the software hashes.
    TEST_ASSERT_FALSE(shrincs_uses_platform_sha256());
}

void test_sl_root_matches_keygen_vectors() {
    for (const auto &v : SHRINCS_KEYGEN) {
        uint8_t sk[SHRINCS_SECKEY_LEN], root[16];
        TEST_ASSERT_EQUAL(SHRINCS_SECKEY_LEN, unhex(v.seckey, sk));
        shrincs_sl_root(sk, sk + 32, root);
        TEST_ASSERT_EQUAL_HEX8_ARRAY_MESSAGE(sk + 48, root, 16, v.structure);
    }
}

void test_sign_matches_spec_signature() {
    uint8_t sk[SHRINCS_SECKEY_LEN], msg[16];
    unhex(SHRINCS_SL_SECKEY, sk);
    size_t msg_len = unhex(SHRINCS_SL_MESSAGE, msg);
    TEST_ASSERT_EQUAL(SHRINCS_SL_SIG_LEN, unhex(SHRINCS_SL_SIGNATURE, want));
    TEST_ASSERT_TRUE(shrincs_sign(sk, msg, msg_len, nullptr, 0, sig));
    TEST_ASSERT_EQUAL_HEX8_ARRAY(want, sig, SHRINCS_SL_SIG_LEN);
}

void test_verify_spec_signature() {
    uint8_t pk[SHRINCS_PUBKEY_LEN], msg[16];
    unhex(SHRINCS_SL_PUBKEY, pk);
    size_t msg_len = unhex(SHRINCS_SL_MESSAGE, msg);
    unhex(SHRINCS_SL_SIGNATURE, want);
    TEST_ASSERT_TRUE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
}

void test_verify_refuses_tampering() {
    uint8_t pk[SHRINCS_PUBKEY_LEN], msg[16];
    unhex(SHRINCS_SL_PUBKEY, pk);
    size_t msg_len = unhex(SHRINCS_SL_MESSAGE, msg);
    unhex(SHRINCS_SL_SIGNATURE, want);
    // another message
    msg[0] ^= 1;
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
    msg[0] ^= 1;
    // another context
    const uint8_t ctx[] = {1};
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, ctx, 1, want, SHRINCS_SL_SIG_LEN));
    // another sf_root: the stateless signature is bound to the stateful half
    pk[47] ^= 1;
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
    pk[47] ^= 1;
    // a flipped bit anywhere: randomizer, FORS, the last hypertree layer
    const size_t flips[] = {1, 100, SHRINCS_SL_SIG_LEN - 1};
    for (size_t at : flips) {
        want[at] ^= 1;
        TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
        want[at] ^= 1;
    }
    // not the stateless prefix, or the wrong length
    want[0] = 0;
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
    want[0] = 0xff;
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN - 1));
    TEST_ASSERT_TRUE(shrincs_verify(pk, msg, msg_len, nullptr, 0, want, SHRINCS_SL_SIG_LEN));
}

void test_sign_with_context_round_trips() {
    uint8_t sk[SHRINCS_SECKEY_LEN], pk[SHRINCS_PUBKEY_LEN], msg[32];
    unhex(SHRINCS_SL_SECKEY, sk);
    unhex(SHRINCS_SL_PUBKEY, pk);
    memset(msg, 0x5a, sizeof(msg));   // a sighash-sized message
    const uint8_t ctx[] = {'g', 'o', 'l', 'd'};
    TEST_ASSERT_TRUE(shrincs_sign(sk, msg, sizeof(msg), ctx, sizeof(ctx), sig));
    TEST_ASSERT_TRUE(shrincs_verify(pk, msg, sizeof(msg), ctx, sizeof(ctx), sig, SHRINCS_SL_SIG_LEN));
    TEST_ASSERT_FALSE(shrincs_verify(pk, msg, sizeof(msg), nullptr, 0, sig, SHRINCS_SL_SIG_LEN));
}

void test_sign_refuses_oversized_input() {
    uint8_t sk[SHRINCS_SECKEY_LEN], msg[SHRINCS_MAX_MSG + 1] = {0};
    unhex(SHRINCS_SL_SECKEY, sk);
    TEST_ASSERT_FALSE(shrincs_sign(sk, msg, sizeof(msg), nullptr, 0, sig));
    for (size_t i = 0; i < SHRINCS_SL_SIG_LEN; i++) TEST_ASSERT_EQUAL_HEX8(0, sig[i]);
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_no_accelerator_in_tests);
    RUN_TEST(test_sl_root_matches_keygen_vectors);
    RUN_TEST(test_sign_matches_spec_signature);
    RUN_TEST(test_verify_spec_signature);
    RUN_TEST(test_verify_refuses_tampering);
    RUN_TEST(test_sign_with_context_round_trips);
    RUN_TEST(test_sign_refuses_oversized_input);
    return UNITY_END();
}
