#pragma once
#include <stddef.h>
#include <stdint.h>
#include "seedqr.h"

// New seeds from entropy the user supplies: dice rolls, coin flips or words
// they draw themselves. There is deliberately no RNG anywhere on this device,
// hardware or pseudo, not even for tests: every bit comes from the user and
// can be re-checked offline.
//
// Dice and coins match SeedSigner (helpers/mnemonic_generation.py) and
// bitcoiner.guide/seed: the input string is hashed with SHA256 and the first
// 16 (12 words) or 32 (24 words) bytes are the BIP39 entropy.

int seed_dice_rolls(int words);   // 50 for 12 words, 99 for 24
int seed_coin_flips(int words);   // 128 for 12 words, 256 for 24

// rolls: ASCII '1'..'6', exactly seed_dice_rolls() of them.
bool seed_from_dice(const char *rolls, size_t n, int words, SeedEntropy *out);
// flips: '1' = heads, '0' = tails, exactly seed_coin_flips() of them.
bool seed_from_coins(const char *flips, size_t n, int words, SeedEntropy *out);

// BIP39 English wordlist.
const char *seed_word(int index);                 // 0..2047
// Index of the first word starting with `prefix` and how many do; 0 if none.
int seed_words_with_prefix(const char *prefix, int *first);
// 12 or 24 word indexes; false if the checksum (last word) is wrong.
bool seed_from_words(const uint16_t *idx, int n, SeedEntropy *out);
// The words that complete the first n-1 words to a valid mnemonic of n words:
// 128 of them for 12 words, 8 for 24 (one per value of the free bits).
int seed_valid_last_words(const uint16_t *idx, int n, uint16_t out[128]);

// Words drawn by hand (e.g. from a box): the first n-1 words plus the last
// word's free bits from coin flips ('1' heads), 7 for 12 words, 3 for 24.
// The flips are used as bits directly, so the last word can be checked by hand.
int seed_final_word_flips(int words);
bool seed_final_word(const uint16_t *idx, int n, const char *flips, SeedEntropy *out);

// Shamir backup (slip39.h): the master secret is made from rolls or flips as
// above (seed_from_dice / seed_from_coins, 16 bytes), and the split's random
// values (identifier, polynomial coefficients) come from this key: an HMAC of
// the same input under its own label, so it tells nothing about the secret,
// and of the split's shape, so another threshold or count gives unrelated
// shares. The same input and shape give the same shares.
void seed_shamir_split_key(const char *input, size_t n, int threshold, int count, uint8_t out[32]);

// The BIP39 word indexes of `e` (12 or 24 of them, checksum included).
int seed_word_indexes(const SeedEntropy &e, uint16_t out[24]);
