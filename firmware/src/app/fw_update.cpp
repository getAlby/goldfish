#include "fw_update.h"

#include <string.h>
#include <wally_crypto.h>

// In lib/wally/wally_amalgamation.c: libwally's own SHA-256, streamed.
extern "C" {
void fw_sha256_begin(void);
void fw_sha256_add(const void *p, size_t n);
void fw_sha256_end(unsigned char out[32]);
}

// PROTOTYPE development key (see fw_update.h).
const uint8_t FW_SIGNING_KEY[32] = {
    0x60, 0x91, 0xc2, 0x94, 0xb5, 0xbb, 0xd8, 0x12, 0xcc, 0xeb, 0x75, 0x38, 0xc3, 0x08, 0xbc, 0xba,
    0x0b, 0x0c, 0xc0, 0x6f, 0x84, 0x73, 0x32, 0x12, 0x11, 0xcc, 0x8a, 0x19, 0x9f, 0x04, 0x1f, 0x17,
};

static uint32_t total, seen;
static uint8_t sig[FW_SIG_LEN];

void fw_verify_begin(uint32_t file_len) {
    total = file_len;
    seen = 0;
    memset(sig, 0, sizeof(sig));
    fw_sha256_begin();
}

void fw_verify_add(const uint8_t *p, size_t n) {
    uint32_t body = total > FW_SIG_LEN ? total - FW_SIG_LEN : 0;
    for (size_t i = 0; i < n;) {
        if (seen < body) {
            size_t k = n - i < body - seen ? n - i : body - seen;
            fw_sha256_add(p + i, k);
            seen += k;
            i += k;
        } else if (seen < total) {
            sig[seen - body] = p[i];
            seen++;
            i++;
        } else {
            seen++;   // past the length given: fails in fw_verify_end
            i++;
        }
    }
}

bool fw_verify_end(const uint8_t key[32]) {
    uint8_t hash[32];
    fw_sha256_end(hash);
    bool ok = total > FW_SIG_LEN && seen == total &&
              wally_ec_sig_verify(key, 32, hash, sizeof(hash), EC_FLAG_SCHNORR, sig, sizeof(sig)) == WALLY_OK;
    memset(hash, 0, sizeof(hash));
    return ok;
}
