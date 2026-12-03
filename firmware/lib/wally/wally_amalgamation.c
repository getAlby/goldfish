// The whole of libwally-core and its libsecp256k1 as one translation unit.
#include "src/amalgamation/combined.c"

// Streaming SHA-256 for firmware updates (fw_update.cpp), which can't hold a
// whole image in RAM: libwally's public wally_sha256 is one-shot. One context,
// one update at a time.
static struct sha256_ctx fw_sha256_ctx;
void fw_sha256_begin(void) { sha256_init(&fw_sha256_ctx); }
void fw_sha256_add(const void *p, size_t n) { sha256_update(&fw_sha256_ctx, p, n); }
void fw_sha256_end(unsigned char out[32]) {
    struct sha256 r;
    if (sha256_done(&fw_sha256_ctx, &r)) memcpy(out, r.u.u8, 32);
    else memset(out, 0, 32);   // fails the signature check
}
