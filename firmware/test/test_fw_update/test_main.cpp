// Firmware update signatures: firmware + 64-byte BIP-340 signature, streamed.
// Run: pio test -e test -f test_fw_update
#include <unity.h>
#include <string.h>
#include <wally_core.h>
#include <wally_crypto.h>
#include "../../src/app/fw_update.h"

static const uint8_t PRIV[32] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
                                 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32};
static uint8_t key[32];                       // PRIV's x-only public key
static uint8_t file[5000 + FW_SIG_LEN];       // a made-up firmware, then its signature
static const size_t BODY = 5000;

void setUp() {}
void tearDown() {}

static void make_file() {
    uint8_t pub[33], hash[32];
    TEST_ASSERT_EQUAL(WALLY_OK, wally_ec_public_key_from_private_key(PRIV, 32, pub, sizeof(pub)));
    memcpy(key, pub + 1, 32);
    for (size_t i = 0; i < BODY; i++) file[i] = (uint8_t)(i * 7 + 3);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_sha256(file, BODY, hash, sizeof(hash)));
    TEST_ASSERT_EQUAL(WALLY_OK, wally_ec_sig_from_bytes(PRIV, 32, hash, 32, EC_FLAG_SCHNORR,
                                                        file + BODY, FW_SIG_LEN));
}

static bool check(const uint8_t *f, uint32_t n, size_t chunk, const uint8_t *k) {
    fw_verify_begin(n);
    for (uint32_t i = 0; i < n; i += chunk) fw_verify_add(f + i, n - i < chunk ? n - i : chunk);
    return fw_verify_end(k);
}

static void test_accepts_signed_in_any_chunks() {
    size_t chunks[] = {1, 7, 64, 512, 4096, sizeof(file)};
    for (size_t c : chunks) TEST_ASSERT_TRUE_MESSAGE(check(file, sizeof(file), c, key), "chunk size");
}

static void test_rejects_changed_firmware() {
    file[1234] ^= 1;
    TEST_ASSERT_FALSE(check(file, sizeof(file), 512, key));
    file[1234] ^= 1;
}

static void test_rejects_changed_signature() {
    file[BODY + 10] ^= 1;
    TEST_ASSERT_FALSE(check(file, sizeof(file), 512, key));
    file[BODY + 10] ^= 1;
}

static void test_rejects_other_key() {
    uint8_t other[32];
    memcpy(other, FW_SIGNING_KEY, 32);
    TEST_ASSERT_FALSE(check(file, sizeof(file), 512, other));
}

static void test_rejects_short_or_long() {
    TEST_ASSERT_FALSE(check(file, FW_SIG_LEN, 512, key));        // a signature, no firmware
    TEST_ASSERT_FALSE(check(file, 10, 512, key));
    fw_verify_begin(sizeof(file) - 1);                            // more bytes than announced
    fw_verify_add(file, sizeof(file));
    TEST_ASSERT_FALSE(fw_verify_end(key));
    fw_verify_begin(sizeof(file));                                // fewer
    fw_verify_add(file, sizeof(file) - 1);
    TEST_ASSERT_FALSE(fw_verify_end(key));
}

int main() {
    wally_init(0);
    make_file();
    UNITY_BEGIN();
    RUN_TEST(test_accepts_signed_in_any_chunks);
    RUN_TEST(test_rejects_changed_firmware);
    RUN_TEST(test_rejects_changed_signature);
    RUN_TEST(test_rejects_other_key);
    RUN_TEST(test_rejects_short_or_long);
    return UNITY_END();
}
