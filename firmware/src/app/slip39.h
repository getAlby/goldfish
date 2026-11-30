#pragma once
#include <stddef.h>
#include <stdint.h>

// SLIP-0039 Shamir backups (https://github.com/satoshilabs/slips/blob/master/slip-0039.md),
// the format of Trezor's Shamir backups. Tested against the spec's vectors and
// Trezor's reference code (python-shamir-mnemonic, in e2e), not yet against a
// wallet app or another device. A master secret is encrypted
// with an optional passphrase, then split so that any `threshold` of `count`
// shares restore it and fewer tell nothing about it. Each share is a list of
// words (20 for a 128-bit secret, 33 for 256 bits) with its own checksum.
//
// The master secret is the BIP-32 seed itself (no BIP-39 step): a Shamir
// wallet has no 12 or 24 seed words, only its shares.
//
// Shares are made from one group (group threshold 1 of 1), the usual setup;
// any valid set of shares is read, groups included.

constexpr int SLIP39_WORDS_128 = 20;            // words in a share of a 128-bit secret
constexpr int SLIP39_WORDS_256 = 33;
constexpr int SLIP39_MAX_SHARES = 16;           // per group, and groups per set
constexpr uint8_t SLIP39_ITERATION_EXP = 1;     // as Trezor and the reference code: 20000 PBKDF2 rounds

struct Slip39Share {
    uint16_t id;                // 15 bits, the same in every share of a set
    uint8_t ext;                // extendable flag (1 for new sets)
    uint8_t exp;                // iteration exponent
    uint8_t group_index, group_threshold, group_count;
    uint8_t member_index, member_threshold;
    uint8_t value[32];
    uint8_t len;                // bytes in value: 16 or 32
};

// The encrypted master secret with what decrypting it needs. Shares hold this
// (never the master secret itself); the passphrase is applied when decrypting.
struct Slip39Secret {
    uint8_t ems[32];
    uint8_t len;
    uint16_t id;
    uint8_t ext, exp;
};

// SLIP-39 English wordlist.
const char *slip39_word(int index);                       // 0..1023, "" otherwise
// Index of the first word starting with `prefix` and how many do; 0 if none.
int slip39_words_with_prefix(const char *prefix, int *first);

// Words of a share (indexes, 20 or 33) -> share. False if the length, the
// checksum or the padding is wrong, or the header doesn't make sense.
bool slip39_decode(const uint16_t *idx, int n, Slip39Share *out);
// Share -> word indexes (checksum included). Returns the word count.
int slip39_encode(const Slip39Share &s, uint16_t out[SLIP39_WORDS_256]);

// Shares of a set agree on these: same id, flags, groups and length (and the
// member threshold within a group). Two shares of the same group and member
// index are the same share entered twice: slip39_add refuses it.
enum Slip39Add {
    SLIP39_ADDED,
    SLIP39_DUPLICATE,      // this share is already in
    SLIP39_OTHER_SET,      // from another backup, or another split of it
    SLIP39_FULL,           // no room for another share
};
Slip39Add slip39_add(Slip39Share *set, int *n, int cap, const Slip39Share &s);

// How far a set is: whole groups (member threshold met) out of group_threshold.
struct Slip39Progress {
    int groups_done, groups_needed;
    // With one group: shares in and shares needed.
    int shares_in, shares_needed;
    bool complete;
};
Slip39Progress slip39_progress(const Slip39Share *set, int n);

// A complete set -> the encrypted master secret. False if the shares don't
// combine (the digest doesn't match: shares from different backups, or a
// wrong word that still fit the checksum).
bool slip39_combine(const Slip39Share *set, int n, Slip39Secret *out);

// Encrypted master secret -> master secret with this passphrase ("" for none).
// Any passphrase gives a valid secret (another wallet). As slow as BIP-39's
// PBKDF2, roughly: 10000 << exp rounds of PBKDF2-HMAC-SHA256.
bool slip39_decrypt(const Slip39Secret &s, const char *passphrase, uint8_t *out);

// A new set from a master secret (16 or 32 bytes): `threshold` of `count`
// shares, one group, no passphrase. There is no RNG on this device: the
// identifier and the polynomial's random coefficients come from `seed`
// (HMAC-SHA256 as a stream), which the caller derives from the user's own
// entropy, kept apart from the master secret. The same seed gives the same shares.
bool slip39_split(const uint8_t *secret, size_t len, int threshold, int count, const uint8_t seed[32],
                  Slip39Share *out);

// Wipe shares and secrets with secure_zero (seedqr.h).
