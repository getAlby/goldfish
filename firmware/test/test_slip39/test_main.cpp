// SLIP-39 Shamir backups: the spec's test vectors, our own splits, and a
// Shamir seed in the wallet.
// Run: pio test -e test -f test_slip39
#include <unity.h>
#include <stdio.h>
#include <string.h>
#include <wally_core.h>
#include <wally_bip32.h>
#include "../../src/app/slip39.h"
#include "../../src/app/wallet.h"
#include "../fixtures/slip39_vectors.h"

static void hex(const uint8_t *b, size_t n, char *out) {
    for (size_t i = 0; i < n; i++) snprintf(out + 2 * i, 3, "%02x", b[i]);
    out[2 * n] = 0;
}

// Words -> indexes; false if a word isn't on the list.
static int to_indexes(const char *mnemonic, uint16_t *idx, int cap) {
    char buf[400];
    snprintf(buf, sizeof(buf), "%s", mnemonic);
    int n = 0;
    for (char *w = strtok(buf, " "); w; w = strtok(nullptr, " ")) {
        int first;
        if (n == cap || slip39_words_with_prefix(w, &first) < 1 || strcmp(slip39_word(first), w)) return -1;
        idx[n++] = uint16_t(first);
    }
    return n;
}

// The whole path a user takes: decode each share, add it, combine, decrypt.
// Returns false wherever it stops.
static bool recover(const Slip39Vector &v, const char *pass, uint8_t *ms, size_t *len) {
    Slip39Share set[16];
    int n = 0;
    for (int i = 0; i < v.n; i++) {
        uint16_t idx[40];
        int w = to_indexes(v.shares[i], idx, 40);
        Slip39Share s;
        if (w < 0 || !slip39_decode(idx, w, &s)) return false;
        if (slip39_add(set, &n, 16, s) != SLIP39_ADDED) return false;
    }
    Slip39Secret sec;
    if (!slip39_combine(set, n, &sec)) return false;
    *len = sec.len;
    return slip39_decrypt(sec, pass, ms);
}

void test_vectors() {
    for (const Slip39Vector &v : SLIP39_VECTORS) {
        uint8_t ms[32];
        size_t len = 0;
        bool ok = recover(v, "TREZOR", ms, &len);
        if (!v.secret[0]) {
            TEST_ASSERT_FALSE_MESSAGE(ok, v.name);
            continue;
        }
        TEST_ASSERT_TRUE_MESSAGE(ok, v.name);
        char h[65];
        hex(ms, len, h);
        TEST_ASSERT_EQUAL_STRING_MESSAGE(v.secret, h, v.name);
        struct ext_key k;
        char *x = nullptr;
        TEST_ASSERT_EQUAL(WALLY_OK, bip32_key_from_seed(ms, len, BIP32_VER_MAIN_PRIVATE, 0, &k));
        TEST_ASSERT_EQUAL(WALLY_OK, bip32_key_to_base58(&k, BIP32_FLAG_KEY_PRIVATE, &x));
        TEST_ASSERT_EQUAL_STRING_MESSAGE(v.xprv, x, v.name);
        wally_free_string(x);
    }
}

// Decoding and encoding again gives the same words, for every valid share.
void test_encode_round_trip() {
    for (const Slip39Vector &v : SLIP39_VECTORS) {
        if (!v.secret[0]) continue;
        for (int i = 0; i < v.n; i++) {
            uint16_t idx[40], again[SLIP39_WORDS_256];
            int w = to_indexes(v.shares[i], idx, 40);
            Slip39Share s;
            TEST_ASSERT_TRUE_MESSAGE(slip39_decode(idx, w, &s), v.name);
            TEST_ASSERT_EQUAL(w, slip39_encode(s, again));
            TEST_ASSERT_EQUAL_UINT16_ARRAY(idx, again, w);
        }
    }
}

void test_wordlist() {
    TEST_ASSERT_EQUAL_STRING("academic", slip39_word(0));
    TEST_ASSERT_EQUAL_STRING("zero", slip39_word(1023));
    TEST_ASSERT_EQUAL_STRING("", slip39_word(1024));
    int first;
    TEST_ASSERT_EQUAL(1, slip39_words_with_prefix("acad", &first));   // four letters pick one word
    TEST_ASSERT_EQUAL_STRING("academic", slip39_word(first));
    TEST_ASSERT_EQUAL(0, slip39_words_with_prefix("abandon", &first));
}

static const uint8_t SECRET[32] = {0x0c, 0x94, 0x90, 0xbc, 0xb3, 0x1d, 0xce, 0x9b, 0x6d, 0x2b, 0x9c,
                                   0x31, 0x52, 0x83, 0xa2, 0x5c, 0x10, 0x2b, 0x88, 0x64, 0xe1, 0x31,
                                   0x5f, 0x30, 0x9d, 0x12, 0x51, 0x23, 0x02, 0xff, 0x76, 0x81};
static const uint8_t SEED_A[32] = {1}, SEED_B[32] = {2};

// Every subset of `t` shares out of `count` (bitmask) recovers the secret; with
// one fewer the set isn't complete.
static void check_all_subsets(const Slip39Share *shares, int t, int count, size_t len) {
    for (unsigned mask = 1; mask < (1u << count); mask++) {
        int k = __builtin_popcount(mask);
        if (k != t && k != t - 1) continue;
        Slip39Share set[16];
        int n = 0;
        for (int i = 0; i < count; i++)
            if (mask >> i & 1) TEST_ASSERT_EQUAL(SLIP39_ADDED, slip39_add(set, &n, 16, shares[i]));
        Slip39Progress p = slip39_progress(set, n);
        TEST_ASSERT_EQUAL(k, p.shares_in);
        TEST_ASSERT_EQUAL(t, p.shares_needed);
        Slip39Secret sec;
        if (k == t - 1) {
            TEST_ASSERT_FALSE(p.complete);
            TEST_ASSERT_FALSE(slip39_combine(set, n, &sec));
            continue;
        }
        TEST_ASSERT_TRUE(p.complete);
        TEST_ASSERT_TRUE(slip39_combine(set, n, &sec));
        uint8_t ms[32];
        TEST_ASSERT_TRUE(slip39_decrypt(sec, "", ms));
        TEST_ASSERT_EQUAL_HEX8_ARRAY(SECRET, ms, len);
    }
}

// Through words and back, as they're written down and typed in.
static void through_words(Slip39Share *shares, int count) {
    for (int i = 0; i < count; i++) {
        uint16_t w[SLIP39_WORDS_256];
        int n = slip39_encode(shares[i], w);
        TEST_ASSERT_EQUAL(shares[i].len == 16 ? SLIP39_WORDS_128 : SLIP39_WORDS_256, n);
        TEST_ASSERT_TRUE(slip39_decode(w, n, &shares[i]));
    }
}

void test_split_and_combine() {
    const int cases[][2] = {{2, 3}, {3, 5}, {2, 2}, {5, 7}, {1, 1}, {7, 16}};
    static const size_t LENS[] = {16, 32};
    for (size_t len : LENS)
        for (auto &c : cases) {
            Slip39Share shares[16];
            TEST_ASSERT_TRUE(slip39_split(SECRET, len, c[0], c[1], SEED_A, shares));
            through_words(shares, c[1]);
            for (int i = 0; i < c[1]; i++) {
                TEST_ASSERT_EQUAL(1, shares[i].ext);
                TEST_ASSERT_EQUAL(SLIP39_ITERATION_EXP, shares[i].exp);
                TEST_ASSERT_EQUAL(i, shares[i].member_index);
            }
            if (c[1] <= 7) check_all_subsets(shares, c[0], c[1], len);
            else {   // 16 shares: 2^16 subsets is too slow with PBKDF2 in each; the last t will do
                Slip39Share set[16];
                int n = 0;
                for (int i = c[1] - c[0]; i < c[1]; i++) slip39_add(set, &n, 16, shares[i]);
                Slip39Secret sec;
                uint8_t ms[32];
                TEST_ASSERT_TRUE(slip39_combine(set, n, &sec));
                TEST_ASSERT_TRUE(slip39_decrypt(sec, "", ms));
                TEST_ASSERT_EQUAL_HEX8_ARRAY(SECRET, ms, len);
            }
        }
}

// No RNG: the same seed gives the same shares, another seed other shares.
void test_split_deterministic() {
    Slip39Share a[3], b[3], c[3];
    TEST_ASSERT_TRUE(slip39_split(SECRET, 16, 2, 3, SEED_A, a));
    TEST_ASSERT_TRUE(slip39_split(SECRET, 16, 2, 3, SEED_A, b));
    TEST_ASSERT_TRUE(slip39_split(SECRET, 16, 2, 3, SEED_B, c));
    TEST_ASSERT_EQUAL_MEMORY(a, b, sizeof(a));
    TEST_ASSERT_TRUE(memcmp(a[0].value, c[0].value, 16) != 0);
    // Shares of two splits don't mix, even of the same secret.
    Slip39Share set[16];
    int n = 0;
    TEST_ASSERT_EQUAL(SLIP39_ADDED, slip39_add(set, &n, 16, a[0]));
    TEST_ASSERT_EQUAL(a[0].id == c[1].id ? SLIP39_ADDED : SLIP39_OTHER_SET, slip39_add(set, &n, 16, c[1]));
    TEST_ASSERT_EQUAL(SLIP39_DUPLICATE, slip39_add(set, &n, 16, a[0]));
}

void test_split_refuses() {
    Slip39Share s[17];
    TEST_ASSERT_FALSE(slip39_split(SECRET, 16, 1, 3, SEED_A, s));   // 1 of 3: three copies of the secret
    TEST_ASSERT_FALSE(slip39_split(SECRET, 16, 4, 3, SEED_A, s));
    TEST_ASSERT_FALSE(slip39_split(SECRET, 16, 2, 17, SEED_A, s));
    TEST_ASSERT_FALSE(slip39_split(SECRET, 20, 2, 3, SEED_A, s));
    TEST_ASSERT_FALSE(slip39_split(SECRET, 16, 0, 3, SEED_A, s));
}

// A changed word is caught by the share's own checksum.
void test_wrong_word() {
    Slip39Share shares[3], s;
    TEST_ASSERT_TRUE(slip39_split(SECRET, 16, 2, 3, SEED_A, shares));
    uint16_t w[SLIP39_WORDS_256];
    int n = slip39_encode(shares[1], w);
    for (int i = 0; i < n; i++) {
        uint16_t keep = w[i];
        w[i] = uint16_t((w[i] + 1) % 1024);
        TEST_ASSERT_FALSE(slip39_decode(w, n, &s));
        w[i] = keep;
    }
    TEST_ASSERT_FALSE(slip39_decode(w, n - 1, &s));
    TEST_ASSERT_TRUE(slip39_decode(w, n, &s));
}

// Vector 4 (2 of 3, passphrase TREZOR) loaded as a wallet.
void test_wallet() {
    const Slip39Vector &v = SLIP39_VECTORS[3];
    Slip39Share set[16];
    int n = 0;
    for (int i = 0; i < v.n; i++) {
        uint16_t idx[40];
        Slip39Share s;
        TEST_ASSERT_TRUE(slip39_decode(idx, to_indexes(v.shares[i], idx, 40), &s));
        slip39_add(set, &n, 16, s);
    }
    Slip39Secret sec;
    TEST_ASSERT_TRUE(slip39_combine(set, n, &sec));
    TEST_ASSERT_TRUE(wallet_load_shamir(sec));
    TEST_ASSERT_TRUE(wallet_is_shamir());
    TEST_ASSERT_FALSE(wallet_has_passphrase());
    SeedEntropy e;
    TEST_ASSERT_FALSE(wallet_entropy(&e));   // no BIP-39 words to back up
    // Without a passphrase: the fingerprint of the master secret decrypted with "".
    uint8_t ms[32];
    char fp[9], want[9];
    TEST_ASSERT_TRUE(slip39_decrypt(sec, "", ms));
    TEST_ASSERT_TRUE(master_secret_fingerprint_hex(ms, sec.len, want));
    wallet_fingerprint_hex(fp);
    TEST_ASSERT_EQUAL_STRING(want, fp);
    // With TREZOR: the vector's key.
    TEST_ASSERT_TRUE(wallet_set_passphrase("TREZOR"));
    TEST_ASSERT_TRUE(wallet_has_passphrase());
    char *x = nullptr;
    TEST_ASSERT_EQUAL(WALLY_OK, bip32_key_to_base58(wallet_root(), BIP32_FLAG_KEY_PRIVATE, &x));
    TEST_ASSERT_EQUAL_STRING(v.xprv, x);
    wally_free_string(x);
    TEST_ASSERT_TRUE(wallet_set_passphrase(""));
    wallet_fingerprint_hex(fp);
    TEST_ASSERT_EQUAL_STRING(want, fp);
    wallet_wipe();
    TEST_ASSERT_FALSE(wallet_is_shamir());
    TEST_ASSERT_FALSE(wallet_has_seed());
    // A BIP-39 seed after it is not Shamir.
    SeedEntropy z = {};
    z.len = 16;
    TEST_ASSERT_TRUE(wallet_load(z));
    TEST_ASSERT_FALSE(wallet_is_shamir());
    TEST_ASSERT_TRUE(wallet_entropy(&e));
    wallet_wipe();
}

void setUp() {}
void tearDown() {}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_wordlist);
    RUN_TEST(test_vectors);
    RUN_TEST(test_encode_round_trip);
    RUN_TEST(test_split_and_combine);
    RUN_TEST(test_split_deterministic);
    RUN_TEST(test_split_refuses);
    RUN_TEST(test_wrong_word);
    RUN_TEST(test_wallet);
    return UNITY_END();
}
