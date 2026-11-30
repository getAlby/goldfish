#pragma once
#include <stddef.h>
#include <stdint.h>
#include "seedqr.h"
#include "slip39.h"

struct ext_key;   // libwally-core, <wally_bip32.h>

// The one seed this device holds, in RAM only. Nothing is ever written to flash:
// unplugging the device, or wallet_wipe(), removes it.

bool wallet_has_seed();
// Derive the root key from SeedQR entropy (no passphrase). Slow on the RP2350:
// BIP39 runs 2048 rounds of PBKDF2-HMAC-SHA512.
bool wallet_load(const SeedEntropy &e);
// A Shamir backup (SLIP-39): the encrypted master secret the shares combined
// to. The master secret is the BIP-32 seed; there are no BIP-39 words, so
// wallet_entropy() has nothing to give. About as slow as wallet_load.
bool wallet_load_shamir(const Slip39Secret &s);
// The loaded seed came from Shamir shares.
bool wallet_is_shamir();
void wallet_wipe();
// BIP-39 passphrase ("25th word"): derive the root key again from the loaded
// seed with `pass`; "" goes back to the seed alone. As slow as wallet_load.
// The bytes are used as given (no NFKD), so callers pass ASCII. Only the
// resulting key is kept, never the passphrase; wallet_wipe() removes it too.
// For a Shamir seed it is SLIP-39's passphrase, which decrypts the master secret.
bool wallet_set_passphrase(const char *pass);
bool wallet_has_passphrase();
// The root key, for signing. nullptr without a seed. Don't copy it.
const struct ext_key *wallet_root();

// Fingerprint of a seed without loading it (as slow as wallet_load).
bool seed_fingerprint_hex(const SeedEntropy &e, char out[9]);
// Fingerprint of a SLIP-39 master secret (16 or 32 bytes) used as the BIP-32 seed.
bool master_secret_fingerprint_hex(const uint8_t *ms, size_t len, char out[9]);

void wallet_fingerprint(uint8_t out[4]);
void wallet_fingerprint_hex(char out[9]);
int wallet_word_count();
// Copy of the loaded seed's entropy, for making a QR backup. The caller wipes it.
// False without a seed, and for a Shamir seed (it has no BIP-39 words).
bool wallet_entropy(SeedEntropy *out);

// Network for the xpub export. Testnet also covers signet and Mutinynet (same
// coin type, xpub version and tb1 addresses). Kept in RAM like everything else:
// back to mainnet on every boot. Signing and Verify address don't use it; they
// read the network from the PSBT's derivation paths or from the address.
bool wallet_testnet();
void wallet_set_testnet(bool testnet);

// Which key Connect wallet shows: the single-sig account, or this seed's key
// for a multisig wallet. RAM only, like the network: single-sig on every boot.
bool wallet_export_multisig();
void wallet_set_export_multisig(bool multisig);

// The account key for a wallet app, as SeedSigner's static export (SLIP-132).
// Native segwit single-sig (BIP-84):
//   mainnet "[fingerprint/84h/0h/0h]zpub...", testnet "[fingerprint/84h/1h/0h]vpub...".
// Native segwit multisig (BIP-48, script type 2), the key a wallet app puts
// into a wsh(sortedmulti) wallet:
//   mainnet "[fingerprint/48h/0h/0h/2h]Zpub...", testnet "[fingerprint/48h/1h/0h/2h]Vpub...".
// Returns length written.
size_t wallet_export_xpub(char *out, size_t cap);
