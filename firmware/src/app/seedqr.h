#pragma once
#include <stddef.h>
#include <stdint.h>

// SeedQR decoding and Standard encoding (https://github.com/SeedSigner/seedsigner/blob/dev/docs/seed_qr/README.md)
//
// Standard SeedQR: numeric QR, each BIP39 word as its 4-digit index (0000-2047),
//                  48 digits for 12 words, 96 for 24.
// Compact SeedQR:  byte QR holding the raw entropy, 16 bytes for 12 words, 32 for 24.
//
// Both decode to BIP39 entropy. The caller turns that into a mnemonic/seed and
// must wipe it (seedqr_wipe) as soon as it is no longer needed.

enum SeedQrResult {
    SEEDQR_OK = 0,
    SEEDQR_NOT_SEEDQR,      // wrong length or characters: probably some other QR
    SEEDQR_BAD_WORD_INDEX,  // a 4-digit group above 2047
    SEEDQR_BAD_CHECKSUM,    // Standard SeedQR whose last word doesn't match
    SEEDQR_TEXT,            // 16/32 bytes, all printable ASCII: a passphrase card, not
                            // Compact entropy (random bytes are that only ~1 in 10^7)
};

struct SeedEntropy {
    uint8_t bytes[32];
    size_t len;             // 16 (12 words) or 32 (24 words)
};

// Decode a scanned QR payload. `data`/`len` are the raw bytes the QR decoder
// returned; for numeric QRs that is the ASCII digit string. `byte_mode`: the
// QR has a byte-mode segment (QrPayload::mode == QR_MODE_BYTE). Compact is
// taken only then, so a numeric or alphanumeric QR of 16/32 characters is no
// seed. Lowercase text of that length is byte mode and still passes, as in SeedSigner.
SeedQrResult seedqr_decode(const uint8_t *data, size_t len, bool byte_mode, SeedEntropy *out);

// Number of BIP39 words for the decoded entropy (12 or 24).
inline int seedqr_word_count(const SeedEntropy &e) { return int(e.len * 3 / 4); }

// The Standard SeedQR payload for `e`: 48 or 96 digits and a NUL, for a QR
// in numeric mode. Phone wallets read this one (BlueWallet skips Compact).
// The caller wipes `out`.
void seedqr_standard(const SeedEntropy &e, char out[97]);

void seedqr_wipe(SeedEntropy *e);

// Wipe that the compiler can't optimise away. For every buffer that held key
// material; shared by the whole app.
void secure_zero(void *p, size_t n);
