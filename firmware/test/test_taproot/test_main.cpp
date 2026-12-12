// Taproot single-sig (BIP-86, key path only): review and signing of PSBTs
// built here with libwally from the "abandon ... about" seed, the one BIP-86's
// test vectors use (test_address checks its addresses). A signature is checked
// independently, with embit, in e2e/test_taproot.py.
// Run: pio test -e test -f test_taproot
#include <unity.h>
#include <string.h>
#include <wally_core.h>
#include <wally_address.h>
#include <wally_bip32.h>
#include <wally_crypto.h>
#include <wally_map.h>
#include <wally_psbt.h>
#include <wally_psbt_members.h>
#include <wally_script.h>
#include <wally_transaction.h>
#include "../../src/app/multisig.h"
#include "../../src/app/psbt_review.h"
#include "../../src/app/wallet.h"

static const uint32_t H = BIP32_INITIAL_HARDENED_CHILD;
static const uint8_t FP[4] = {0x73, 0xc5, 0xda, 0x0a};
static const uint8_t THEIRS[22] = {0x00, 0x14, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20};
static uint8_t raw[8192];
static size_t raw_len;

// Our key at m/purpose'/0'/0'/chain/index: its x-only form and the script
// paying to it, P2TR (BIP-86) or P2WPKH (BIP-84).
struct Ours {
    uint32_t path[5];
    uint8_t xonly[EC_XONLY_PUBLIC_KEY_LEN];
    uint8_t pub[EC_PUBLIC_KEY_LEN];
    uint8_t script[34];
    size_t script_len;
};

static Ours ours(uint32_t purpose, uint32_t chain, uint32_t index) {
    Ours o;
    const uint32_t path[5] = {H | purpose, H | 0, H | 0, chain, index};
    memcpy(o.path, path, sizeof(path));
    struct ext_key k;
    TEST_ASSERT_EQUAL(WALLY_OK, bip32_key_from_parent_path(wallet_root(), path, 5, BIP32_FLAG_KEY_PRIVATE, &k));
    memcpy(o.pub, k.pub_key, sizeof(o.pub));
    memcpy(o.xonly, k.pub_key + 1, sizeof(o.xonly));
    if (purpose == 86) {
        uint8_t tweaked[EC_PUBLIC_KEY_LEN];
        TEST_ASSERT_EQUAL(WALLY_OK, wally_ec_public_key_bip341_tweak(k.pub_key, EC_PUBLIC_KEY_LEN, nullptr, 0, 0,
                                                                     tweaked, sizeof(tweaked)));
        o.script[0] = 0x51;
        o.script[1] = 32;
        memcpy(o.script + 2, tweaked + 1, 32);
        o.script_len = 34;
    } else {
        TEST_ASSERT_EQUAL(WALLY_OK, wally_witness_program_from_bytes(k.pub_key, EC_PUBLIC_KEY_LEN, WALLY_SCRIPT_HASH160,
                                                                     o.script, sizeof(o.script), &o.script_len));
    }
    return o;
}

// A PSBT spending `n_in` coins of 100,000 from our taproot receive addresses
// 0.., paying 50,000 to someone else and the rest less 1,000 per input fee to
// our taproot change 1/0, with the key paths a wallet app adds. No previous
// transactions: taproot needs none. With `pays`, the change output pays its
// script instead (the key path still names 1/0).
static struct wally_psbt *make(size_t n_in, const Ours *pays = nullptr) {
    struct wally_tx *tx = nullptr;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_init_alloc(2, 0, n_in, 2, &tx));
    for (size_t i = 0; i < n_in; i++) {
        uint8_t txid[32];
        memset(txid, int(0x40 + i), sizeof(txid));
        TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_add_raw_input(tx, txid, sizeof(txid), uint32_t(i), 0xfffffffd, nullptr, 0,
                                                           nullptr, 0));
    }
    const Ours change = ours(86, 1, 0);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_add_raw_output(tx, 50000, THEIRS, sizeof(THEIRS), 0));
    const Ours &script = pays ? *pays : change;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_add_raw_output(tx, n_in * 100000 - 50000 - n_in * 1000, script.script,
                                                        script.script_len, 0));
    struct wally_psbt *p = nullptr;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_init_alloc(0, n_in, 2, 0, 0, &p));
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_set_global_tx(p, tx));
    wally_tx_free(tx);
    for (size_t i = 0; i < n_in; i++) {
        const Ours in = ours(86, 0, uint32_t(i));
        struct wally_tx_output *utxo = nullptr;
        TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_output_init_alloc(100000, in.script, in.script_len, &utxo));
        TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_set_input_witness_utxo(p, i, utxo));
        wally_tx_output_free(utxo);
        TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_input_taproot_keypath(p, uint32_t(i), 0, in.xonly, 32, nullptr, 0,
                                                                         FP, 4, in.path, 5));
    }
    TEST_ASSERT_EQUAL(WALLY_OK,
                      wally_psbt_add_output_taproot_keypath(p, 1, 0, change.xonly, 32, nullptr, 0, FP, 4, change.path, 5));
    return p;
}

static PsbtError review(struct wally_psbt *p, PsbtReview *r) {
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_to_bytes(p, 0, raw, sizeof(raw), &raw_len));
    wally_psbt_free(p);
    return psbt_load(raw, raw_len, r);
}

void setUp() {
    multisig_clear();
    SeedEntropy e;
    memset(&e, 0, sizeof(e));
    e.len = 16;                                   // "abandon ... about", fingerprint 73c5da0a
    TEST_ASSERT_TRUE(wallet_load(e));
}

void tearDown() { psbt_clear(); }

void test_review_and_sign() {
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_OK, review(make(1), &r));
    TEST_ASSERT_TRUE(r.taproot);
    TEST_ASSERT_FALSE(r.testnet);
    TEST_ASSERT_EQUAL_UINT64(100000, r.input_total);
    TEST_ASSERT_EQUAL_UINT64(50000, r.spend);
    TEST_ASSERT_EQUAL_UINT64(49000, r.change);
    TEST_ASSERT_EQUAL_UINT64(1000, r.fee);
    TEST_ASSERT_TRUE(r.outputs[1].is_change);
    TEST_ASSERT_EQUAL_STRING("m/86h/0h/0h/1/0", r.outputs[1].path);
    TEST_ASSERT_EQUAL_STRING("bc1p3qkhfews2uk44qtvauqyr2ttdsw7svhkl9nkm9s9c3x4ax5h60wqwruhk7", r.outputs[1].address);
    TEST_ASSERT_EQUAL(1, psbt_sign());

    // The signed PSBT carries one key-path signature (64 bytes:
    // SIGHASH_DEFAULT), and none of the UTXOs or key paths it came with.
    uint8_t out[8192];
    size_t n = psbt_serialize(out, sizeof(out));
    TEST_ASSERT_GREATER_THAN(0, n);
    struct wally_psbt *s = nullptr;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_from_bytes(out, n, 0, &s));
    size_t sig_len = 0;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_get_input_taproot_signature_len(s, 0, &sig_len));
    TEST_ASSERT_EQUAL(64, sig_len);
    TEST_ASSERT_EQUAL(0, s->inputs[0].taproot_leaf_paths.num_items);
    TEST_ASSERT_NULL(s->inputs[0].witness_utxo);
    TEST_ASSERT_EQUAL(0, s->outputs[1].taproot_leaf_paths.num_items);
    wally_psbt_free(s);
}

// A taproot signature commits to every input's amount and script, so several
// inputs need no previous transactions, unlike native SegWit's.
void test_several_inputs_without_previous_tx() {
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_OK, review(make(3), &r));
    TEST_ASSERT_EQUAL(3, r.n_inputs);
    TEST_ASSERT_EQUAL_UINT64(3000, r.fee);
    // 11 + 3 * 58 + two outputs (31 + 43) = 259 vB
    TEST_ASSERT_EQUAL_UINT32(12, r.fee_rate);
    TEST_ASSERT_EQUAL(3, psbt_sign());
}

void test_input_vsize() {
    TEST_ASSERT_EQUAL_UINT32(58, psbt_input_vsize(0, 0, true));
    TEST_ASSERT_EQUAL_UINT32(68, psbt_input_vsize(0, 0));
}

// Script paths are refused: a merkle root would change the key libwally
// signs with away from the address review checked.
void test_merkle_root_refused() {
    struct wally_psbt *p = make(1);
    uint8_t root[32];
    memset(root, 0x5a, sizeof(root));
    TEST_ASSERT_EQUAL(WALLY_OK, wally_map_add_integer(&p->inputs[0].psbt_fields, 0x18, root, sizeof(root)));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_UNSUPPORTED, review(p, &r));
    TEST_ASSERT_EQUAL(0, psbt_sign());
}

// Our key named in a script leaf is a script path too: not ours to sign.
void test_key_in_leaf_refused() {
    struct wally_psbt *p = make(1);
    wally_map_clear(&p->inputs[0].taproot_leaf_paths);
    wally_map_clear(&p->inputs[0].taproot_leaf_hashes);
    const Ours in = ours(86, 0, 0);
    uint8_t leaf[32];
    memset(leaf, 0x33, sizeof(leaf));
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_input_taproot_keypath(p, 0, 0, in.xonly, 32, leaf, sizeof(leaf), FP, 4,
                                                                     in.path, 5));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_NOT_OUR_SEED, review(p, &r));
}

// Change claimed at 1/0 that pays 1/1's script isn't our change.
void test_change_wrong_script_suspicious() {
    const Ours other = ours(86, 1, 1);
    struct wally_psbt *p = make(1, &other);
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_SUSPICIOUS, review(p, &r));
    TEST_ASSERT_TRUE(r.outputs[1].suspicious);
}

// Native SegWit change from a taproot spend lands in another wallet of a
// wallet app's: refused like an output in another account.
void test_segwit_change_from_taproot_refused() {
    const Ours seg = ours(84, 1, 0);
    struct wally_psbt *p = make(1, &seg);
    wally_map_clear(&p->outputs[1].taproot_leaf_paths);
    wally_map_clear(&p->outputs[1].taproot_leaf_hashes);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_output_keypath(p, 1, seg.pub, sizeof(seg.pub), FP, 4, seg.path, 5));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_OTHER_ACCOUNT, review(p, &r));
}

// One kind of input per transaction: taproot next to native SegWit is refused.
void test_mixed_input_types_refused() {
    struct wally_psbt *p = make(2);
    const Ours seg = ours(84, 0, 0);
    struct wally_tx_output *utxo = nullptr;
    TEST_ASSERT_EQUAL(WALLY_OK, wally_tx_output_init_alloc(100000, seg.script, seg.script_len, &utxo));
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_set_input_witness_utxo(p, 1, utxo));
    wally_tx_output_free(utxo);
    wally_map_clear(&p->inputs[1].taproot_leaf_paths);
    wally_map_clear(&p->inputs[1].taproot_leaf_hashes);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_input_keypath(p, 1, seg.pub, sizeof(seg.pub), FP, 4, seg.path, 5));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_UNSUPPORTED, review(p, &r));
}

// SIGHASH_ALL spelled out is fine (65-byte signature); anything else isn't.
void test_sighash() {
    struct wally_psbt *p = make(1);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_set_input_sighash(p, 0, WALLY_SIGHASH_ALL));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_OK, review(p, &r));
    TEST_ASSERT_EQUAL(1, psbt_sign());
    psbt_clear();
    p = make(1);
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_set_input_sighash(p, 0, WALLY_SIGHASH_NONE));
    TEST_ASSERT_EQUAL(PSBT_SIGHASH, review(p, &r));
}

// Another seed's taproot input says so, and an input whose key path has
// fingerprint 00000000 asks for the key with its origin.
void test_not_ours() {
    struct wally_psbt *p = make(1);
    wally_map_clear(&p->inputs[0].taproot_leaf_paths);
    wally_map_clear(&p->inputs[0].taproot_leaf_hashes);
    const Ours in = ours(86, 0, 0);
    const uint8_t zero[4] = {0, 0, 0, 0};
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_input_taproot_keypath(p, 0, 0, in.xonly, 32, nullptr, 0, zero, 4,
                                                                     in.path, 5));
    PsbtReview r;
    TEST_ASSERT_EQUAL(PSBT_NO_FINGERPRINT, review(p, &r));
    psbt_clear();
    p = make(1);
    wally_map_clear(&p->inputs[0].taproot_leaf_paths);
    wally_map_clear(&p->inputs[0].taproot_leaf_hashes);
    const uint8_t other[4] = {1, 2, 3, 4};
    TEST_ASSERT_EQUAL(WALLY_OK, wally_psbt_add_input_taproot_keypath(p, 0, 0, in.xonly, 32, nullptr, 0, other, 4,
                                                                     in.path, 5));
    TEST_ASSERT_EQUAL(PSBT_NOT_OUR_SEED, review(p, &r));
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_review_and_sign);
    RUN_TEST(test_several_inputs_without_previous_tx);
    RUN_TEST(test_input_vsize);
    RUN_TEST(test_merkle_root_refused);
    RUN_TEST(test_key_in_leaf_refused);
    RUN_TEST(test_change_wrong_script_suspicious);
    RUN_TEST(test_segwit_change_from_taproot_refused);
    RUN_TEST(test_mixed_input_types_refused);
    RUN_TEST(test_sighash);
    RUN_TEST(test_not_ours);
    return UNITY_END();
}
