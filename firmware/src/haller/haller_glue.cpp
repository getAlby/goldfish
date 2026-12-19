// Haller-2 lite in the signer: the engine on blocks lent by the signer. See haller_glue.h.
#include "haller_glue.h"
#include <stdlib.h>
#include <string.h>
#include <wally_bip32.h>
#include <wally_bip39.h>
#include <wally_core.h>
extern "C" {
#include "int8/hw8_bench.h"
// the weights, in flash, read in place (weights.S): the engine's blob, and its 8-bit networks for this build
extern const uint8_t haller_model_blob[], haller_model_blob_end[];
extern const uint8_t haller_int8_blob[], haller_int8_blob_end[];
}
#include "../app/seedqr.h"   // secure_zero

__attribute__((weak)) void platform_haller_progress(const haller_progress *) {}

static size_t up16(size_t n) { return (n + 15) & ~(size_t)15; }

static HallerBlock aligned(HallerBlock b) {
    uintptr_t p = (uintptr_t)b.p, a = (p + 15) & ~(uintptr_t)15;
    if (!b.p || b.n < a - p + 16) return {nullptr, 0};
    return {(uint8_t *)a, (b.n - (a - p)) & ~(size_t)15};
}

static size_t model_bytes() {
    return haller_model_memory_size(haller_model_blob, (size_t)(haller_model_blob_end - haller_model_blob));
}

size_t haller_small_bytes() { return up16(model_bytes()) + up16(haller_ctx_memory_size()); }

// The BIP32 fingerprint of a mnemonic, no passphrase: what the engine compares with the one written on the page.
static int fingerprint(const char *mnemonic, size_t length, uint8_t out[4], void *) {
    char words[24 * 9];
    if (length >= sizeof(words)) return -1;
    memcpy(words, mnemonic, length);
    words[length] = 0;
    uint8_t seed[BIP39_SEED_LEN_512];
    ext_key key;
    int ok = bip39_mnemonic_to_seed512(words, nullptr, seed, sizeof(seed)) == WALLY_OK &&
             bip32_key_from_seed(seed, sizeof(seed), BIP32_VER_MAIN_PRIVATE, 0, &key) == WALLY_OK &&
             bip32_key_get_fingerprint(&key, out, 4) == WALLY_OK;
    secure_zero(words, sizeof(words));
    secure_zero(seed, sizeof(seed));
    secure_zero(&key, sizeof(key));
    return ok ? 0 : -1;
}

// What a reading wrote in a block cleared before it: up to its last byte that isn't zero (a byte written as zero at
// the very end is missed: a few bytes at most).
static size_t used_from_start(const uint8_t *p, size_t n) {
    while (n && !p[n - 1]) n--;
    return n;
}
// The search block fills from both ends (the objects up, the box table down): all of it but its longest zero run.
static size_t used_both_ends(const uint8_t *p, size_t n) {
    size_t best = 0, run = 0;
    for (size_t i = 0; i < n; i++) {
        run = p[i] ? 0 : run + 1;
        if (run > best) best = run;
    }
    return n - best;
}

int haller_page_read(const uint8_t *pic, int w, int h, void *small, HallerBlock memo, HallerBlock search,
                     haller_progress_fn progress, void *user, haller_result *r, HallerUse *use) {
    static bool int8_open;
    if (!int8_open) {   // the 8-bit networks, once: their arrays in flash
        if (hw8_bench_open(haller_int8_blob, (size_t)(haller_int8_blob_end - haller_int8_blob))) return HALLER_ERR_MODEL;
        int8_open = true;
    }
    memset(use, 0, sizeof(*use));
    memo = aligned(memo);
    search = aligned(search);
    if (!small || ((uintptr_t)small & 15) || !memo.p || !search.p) return HALLER_ERR_ARGUMENT;
    uint8_t *model_mem = (uint8_t *)small, *ctx_mem = model_mem + up16(model_bytes());
    haller_model *model;
    int err = haller_model_open(&model, haller_model_blob, (size_t)(haller_model_blob_end - haller_model_blob),
                                model_mem, model_bytes());
    if (err < 0) return err;
    // the work block: the largest the heap gives, as it also holds the analysis at the end of a 24-word reading
    size_t sn = HALLER_SCRATCH_BYTES;
    void *raw = malloc(sn + 15);
    if (!raw) raw = malloc((sn = HALLER_SCRATCH_MIN) + 15);
    if (!raw) return HALLER_ERR_MEMORY;
    HallerBlock scratch = aligned({(uint8_t *)raw, sn + 15});
    memset(scratch.p, 0, scratch.n);   // cleared first, so that what the reading used can be measured after it
    memset(memo.p, 0, memo.n);
    memset(search.p, 0, search.n);
    haller_ctx *ctx;
    err = haller_init_parts(&ctx, model, ctx_mem, haller_ctx_memory_size(), memo.p, memo.n, scratch.p, scratch.n,
                            search.p, search.n);
    if (err == HALLER_OK) {
        haller_set_fingerprint(ctx, fingerprint, nullptr);
        err = haller_read(ctx, pic, w, h, w, progress, user, r);
        use->memo = used_from_start(memo.p, memo.n);
        use->scratch = used_from_start(scratch.p, scratch.n);
        use->search = used_both_ends(search.p, search.n);
        haller_wipe(ctx);
    }
    use->memo_n = memo.n, use->scratch_n = scratch.n, use->search_n = search.n;
    secure_zero(scratch.p, scratch.n);   // all of it, also what haller_wipe did not mark
    secure_zero(memo.p, memo.n);
    secure_zero(search.p, search.n);
    secure_zero(ctx_mem, haller_ctx_memory_size());
    free(raw);
    return err;
}

bool haller_page_word_image(const uint8_t *pic, int w, int h, const haller_result *r, int k, uint8_t *out, int ow,
                            int oh) {
    if (k < 0 || k >= r->count) return false;
    return haller_word_image(pic, w, h, w, &r->words[k], out, ow, oh) == HALLER_OK;
}
