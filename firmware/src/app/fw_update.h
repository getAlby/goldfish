#pragma once
// Firmware updates from a microSD card, so the board never has to show up as
// a USB drive. The card holds FW_FILE: the board's firmware.bin with a 64-byte
// BIP-340 Schnorr signature appended, over SHA-256 of firmware.bin, by the key
// in FW_SIGNING_KEY (made by sign_update.py). Anything else is refused.
//
// PROTOTYPE: FW_SIGNING_KEY is a development key whose secret lives only on
// one machine (firmware/fw_signing_dev.key, ignored by git). A release needs a
// real key and a signing step in release.yml. No downgrade check yet: any
// signed image is accepted, older ones too.
#include <stddef.h>
#include <stdint.h>

#define FW_FILE "goldfish.bin"
#define FW_SIG_LEN 64

extern const uint8_t FW_SIGNING_KEY[32];   // x-only public key

enum FwResult {
    FW_OK,            // checked and staged; the board restarts into it
    FW_NO_CARD,       // no card, or it can't be read
    FW_NO_FILE,       // no FW_FILE on the card
    FW_BAD_FILE,      // too small or too big to be firmware
    FW_BAD_SIG,       // not signed by FW_SIGNING_KEY
    FW_WRITE_FAILED,  // the board couldn't store it
};

// Checks a file streamed through in order, in chunks of any size: hashes all
// but the last FW_SIG_LEN bytes and keeps those as the signature.
void fw_verify_begin(uint32_t file_len);
void fw_verify_add(const uint8_t *p, size_t n);
// True if the signature is by key (x-only, 32 bytes) over the firmware's hash.
bool fw_verify_end(const uint8_t key[32]);

// One per target. Reads FW_FILE off the card, checks it with the above while
// it stores the firmware part, then hands it to the bootloader and restarts.
// Returns only when it didn't (never FW_OK on the board). progress: 0..100.
FwResult platform_update_from_card(void (*progress)(int percent));
