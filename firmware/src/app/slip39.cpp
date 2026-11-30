#include "slip39.h"
#include "seedqr.h"   // secure_zero
#include <string.h>
#include <wally_core.h>
#include <wally_crypto.h>

extern const char *const SLIP39_ENGLISH[1024];   // slip39_english.cpp

// Constants from the spec and the reference implementation (python-shamir-mnemonic).
static const int CHECKSUM_WORDS = 3, DIGEST_LEN = 4, ROUNDS = 4;
static const uint32_t BASE_ITERATIONS = 10000;
static const uint8_t SECRET_INDEX = 255, DIGEST_INDEX = 254;

const char *slip39_word(int index) { return index >= 0 && index < 1024 ? SLIP39_ENGLISH[index] : ""; }

int slip39_words_with_prefix(const char *prefix, int *first) {
    size_t n = strlen(prefix);
    int count = 0;
    *first = -1;
    for (int i = 0; i < 1024; i++) {
        if (strncmp(SLIP39_ENGLISH[i], prefix, n) != 0) continue;
        if (*first < 0) *first = i;
        count++;
    }
    return count;
}

// ---------------------------------------------------------------- checksum
// RS1024 over 10-bit words, customised with "shamir" (or "shamir_extendable").
static uint32_t rs1024_polymod(const char *cs, const uint16_t *v, int n, int zeros) {
    static const uint32_t GEN[10] = {0xE0E040,   0x1C1C080,  0x3838100,  0x7070200,  0xE0E0009,
                                     0x1C0C2412, 0x38086C24, 0x3090FC48, 0x21B1F890, 0x3F3F120};
    uint32_t chk = 1;
    int len = (int)strlen(cs);
    for (int i = 0; i < len + n + zeros; i++) {
        uint32_t x = i < len ? uint8_t(cs[i]) : i < len + n ? v[i - len] : 0;
        uint32_t b = chk >> 20;
        chk = ((chk & 0xFFFFF) << 10) ^ x;
        for (int k = 0; k < 10; k++)
            if ((b >> k) & 1) chk ^= GEN[k];
    }
    return chk;
}

static const char *customization(uint8_t ext) { return ext ? "shamir_extendable" : "shamir"; }

// ---------------------------------------------------------------- GF(256)
// Rijndael's field (x^8 + x^4 + x^3 + x + 1), generator 3, as the spec.
struct GfTables {
    uint8_t exp[255], log[256];
    constexpr GfTables() : exp(), log() {
        unsigned p = 1;
        for (int i = 0; i < 255; i++) {
            exp[i] = uint8_t(p);
            log[p] = uint8_t(i);
            p = p ^ (p << 1);              // times 3
            if (p & 0x100) p ^= 0x11B;
        }
    }
};
static constexpr GfTables GF;

// The polynomial through the k points (xs[i], ys[i]) at x, byte by byte (Lagrange).
static void interpolate(const uint8_t *xs, const uint8_t *const *ys, int k, size_t len, uint8_t x, uint8_t *out) {
    for (int i = 0; i < k; i++)
        if (xs[i] == x) { memcpy(out, ys[i], len); return; }
    int log_prod = 0;
    for (int i = 0; i < k; i++) log_prod += GF.log[xs[i] ^ x];
    memset(out, 0, len);
    for (int i = 0; i < k; i++) {
        int basis = log_prod - GF.log[xs[i] ^ x];
        for (int j = 0; j < k; j++)
            if (j != i) basis -= GF.log[xs[i] ^ xs[j]];
        basis = ((basis % 255) + 255) % 255;
        for (size_t b = 0; b < len; b++)
            if (ys[i][b]) out[b] ^= GF.exp[(GF.log[ys[i][b]] + basis) % 255];
    }
}

static void digest(const uint8_t *random_part, size_t rlen, const uint8_t *secret, size_t len, uint8_t out[DIGEST_LEN]) {
    uint8_t h[32];
    wally_hmac_sha256(random_part, rlen, secret, len, h, sizeof(h));
    memcpy(out, h, DIGEST_LEN);
    secure_zero(h, sizeof(h));
}

// ---------------------------------------------------------------- shares <-> words
// Bits of a share, most significant first: id (15), ext (1), exponent (4),
// group index, group threshold - 1, group count - 1, member index,
// member threshold - 1 (4 each), the value padded at the front to whole
// 10-bit words, then 3 checksum words.
static int value_words(int len) { return (len * 8 + 9) / 10; }

int slip39_encode(const Slip39Share &s, uint16_t out[SLIP39_WORDS_256]) {
    uint32_t a = uint32_t(s.id & 0x7FFF) << 5 | uint32_t(s.ext & 1) << 4 | (s.exp & 15);
    uint32_t b = uint32_t(s.group_index & 15) << 16 | uint32_t((s.group_threshold - 1) & 15) << 12 |
                 uint32_t((s.group_count - 1) & 15) << 8 | uint32_t(s.member_index & 15) << 4 |
                 uint32_t((s.member_threshold - 1) & 15);
    out[0] = uint16_t(a >> 10); out[1] = uint16_t(a & 1023);
    out[2] = uint16_t(b >> 10); out[3] = uint16_t(b & 1023);
    int vw = value_words(s.len), pad = vw * 10 - s.len * 8;
    for (int w = 0; w < vw; w++) {
        uint16_t v = 0;
        for (int k = 0; k < 10; k++) {
            int bit = w * 10 + k - pad;   // bit of the value, from its most significant
            int on = bit >= 0 && ((s.value[bit / 8] >> (7 - bit % 8)) & 1);
            v = uint16_t(v << 1 | on);
        }
        out[4 + w] = v;
    }
    int n = 4 + vw;
    uint32_t pm = rs1024_polymod(customization(s.ext), out, n, CHECKSUM_WORDS) ^ 1;
    for (int i = 0; i < CHECKSUM_WORDS; i++) out[n + i] = uint16_t((pm >> (10 * (CHECKSUM_WORDS - 1 - i))) & 1023);
    return n + CHECKSUM_WORDS;
}

bool slip39_decode(const uint16_t *idx, int n, Slip39Share *out) {
    memset(out, 0, sizeof(*out));
    if (n != SLIP39_WORDS_128 && n != SLIP39_WORDS_256) return false;
    for (int i = 0; i < n; i++)
        if (idx[i] > 1023) return false;
    uint32_t a = uint32_t(idx[0]) << 10 | idx[1], b = uint32_t(idx[2]) << 10 | idx[3];
    Slip39Share s = {};
    s.id = uint16_t(a >> 5);
    s.ext = uint8_t((a >> 4) & 1);
    s.exp = uint8_t(a & 15);
    if (rs1024_polymod(customization(s.ext), idx, n, 0) != 1) return false;
    s.group_index = uint8_t(b >> 16);
    s.group_threshold = uint8_t(((b >> 12) & 15) + 1);
    s.group_count = uint8_t(((b >> 8) & 15) + 1);
    s.member_index = uint8_t((b >> 4) & 15);
    s.member_threshold = uint8_t((b & 15) + 1);
    if (s.group_threshold > s.group_count) return false;
    int vw = n - 4 - CHECKSUM_WORDS;
    s.len = uint8_t(n == SLIP39_WORDS_128 ? 16 : 32);
    int pad = vw * 10 - s.len * 8;
    for (int w = 0; w < vw; w++)
        for (int k = 0; k < 10; k++) {
            int bit = w * 10 + k - pad;
            int on = (idx[4 + w] >> (9 - k)) & 1;
            if (bit < 0) {
                if (on) return false;   // padding must be zero
            } else if (on) {
                s.value[bit / 8] |= uint8_t(0x80 >> (bit % 8));
            }
        }
    *out = s;
    secure_zero(&s, sizeof(s));
    return true;
}

// ---------------------------------------------------------------- sets
static bool same_set(const Slip39Share &a, const Slip39Share &b) {
    return a.id == b.id && a.ext == b.ext && a.exp == b.exp && a.group_threshold == b.group_threshold &&
           a.group_count == b.group_count && a.len == b.len &&
           (a.group_index != b.group_index || a.member_threshold == b.member_threshold);
}

Slip39Add slip39_add(Slip39Share *set, int *n, int cap, const Slip39Share &s) {
    for (int i = 0; i < *n; i++) {
        if (!same_set(set[i], s)) return SLIP39_OTHER_SET;
        if (set[i].group_index == s.group_index && set[i].member_index == s.member_index)
            return memcmp(set[i].value, s.value, s.len) ? SLIP39_OTHER_SET : SLIP39_DUPLICATE;
    }
    if (*n >= cap) return SLIP39_FULL;
    set[(*n)++] = s;
    return SLIP39_ADDED;
}

// Shares of group g in the set, and its member threshold.
static int group_shares(const Slip39Share *set, int n, int g, int *threshold) {
    int c = 0;
    for (int i = 0; i < n; i++)
        if (set[i].group_index == g) { c++; *threshold = set[i].member_threshold; }
    return c;
}

Slip39Progress slip39_progress(const Slip39Share *set, int n) {
    Slip39Progress p = {};
    if (!n) return p;
    p.groups_needed = set[0].group_threshold;
    for (int g = 0; g < 16; g++) {
        int t = 0, c = group_shares(set, n, g, &t);
        if (c && c >= t) p.groups_done++;
    }
    if (set[0].group_count == 1) {
        p.shares_in = n;
        p.shares_needed = set[0].member_threshold;
    }
    p.complete = p.groups_done >= p.groups_needed;
    return p;
}

bool slip39_combine(const Slip39Share *set, int n, Slip39Secret *out) {
    memset(out, 0, sizeof(*out));
    if (!slip39_progress(set, n).complete) return false;
    const size_t len = set[0].len;
    uint8_t gx[16], gsecret[16][32], tmp[32];
    const uint8_t *gy[16];
    int groups = 0;
    bool ok = true;
    for (int g = 0; g < 16 && groups < set[0].group_threshold && ok; g++) {
        int t = 0;
        if (group_shares(set, n, g, &t) < t || !t) continue;
        // The group's secret from its first t shares.
        uint8_t mx[16];
        const uint8_t *my[16];
        int k = 0;
        for (int i = 0; i < n && k < t; i++)
            if (set[i].group_index == g) { mx[k] = set[i].member_index; my[k++] = set[i].value; }
        if (t == 1) {
            memcpy(gsecret[groups], my[0], len);
        } else {
            interpolate(mx, my, k, len, SECRET_INDEX, gsecret[groups]);
            interpolate(mx, my, k, len, DIGEST_INDEX, tmp);
            uint8_t d[DIGEST_LEN];
            digest(tmp + DIGEST_LEN, len - DIGEST_LEN, gsecret[groups], len, d);
            ok = memcmp(d, tmp, DIGEST_LEN) == 0;
        }
        gx[groups] = uint8_t(g);
        gy[groups] = gsecret[groups];
        groups++;
    }
    const int gt = set[0].group_threshold;
    if (ok && groups == gt) {
        if (gt == 1) {
            memcpy(out->ems, gsecret[0], len);
        } else {
            interpolate(gx, gy, gt, len, SECRET_INDEX, out->ems);
            interpolate(gx, gy, gt, len, DIGEST_INDEX, tmp);
            uint8_t d[DIGEST_LEN];
            digest(tmp + DIGEST_LEN, len - DIGEST_LEN, out->ems, len, d);
            ok = memcmp(d, tmp, DIGEST_LEN) == 0;
        }
    } else {
        ok = false;
    }
    secure_zero(gsecret, sizeof(gsecret));
    secure_zero(tmp, sizeof(tmp));
    if (!ok) { secure_zero(out, sizeof(*out)); return false; }
    out->len = uint8_t(len);
    out->id = set[0].id;
    out->ext = set[0].ext;
    out->exp = set[0].exp;
    return true;
}

// ---------------------------------------------------------------- encryption
// A four-round Feistel network, PBKDF2-HMAC-SHA256 as the round function.
static bool feistel(const uint8_t *in, size_t len, const char *pass, uint8_t exp, uint16_t id, uint8_t ext,
                    bool decrypt, uint8_t *out) {
    if (len != 16 && len != 32) return false;
    const size_t half = len / 2, plen = strlen(pass);
    if (plen > 256) return false;
    uint8_t l[16], r[16], f[PBKDF2_HMAC_SHA256_LEN], key[1 + 256], salt[8 + 16];
    memcpy(l, in, half);
    memcpy(r, in + half, half);
    memcpy(key + 1, pass, plen);
    size_t s0 = 0;
    if (!ext) {
        memcpy(salt, "shamir", 6);
        salt[6] = uint8_t(id >> 8);
        salt[7] = uint8_t(id);
        s0 = 8;
    }
    const uint32_t iterations = (BASE_ITERATIONS << exp) / ROUNDS;
    bool ok = true;
    for (int k = 0; k < ROUNDS && ok; k++) {
        key[0] = uint8_t(decrypt ? ROUNDS - 1 - k : k);
        memcpy(salt + s0, r, half);
        ok = wally_pbkdf2_hmac_sha256(key, 1 + plen, salt, s0 + half, 0, iterations, f, sizeof(f)) == WALLY_OK;
        for (size_t i = 0; i < half; i++) {   // l, r = r, l ^ f
            uint8_t t = r[i];
            r[i] = l[i] ^ f[i];
            l[i] = t;
        }
    }
    memcpy(out, r, half);
    memcpy(out + half, l, half);
    secure_zero(l, sizeof(l));
    secure_zero(r, sizeof(r));
    secure_zero(f, sizeof(f));
    secure_zero(key, sizeof(key));
    secure_zero(salt, sizeof(salt));
    if (!ok) secure_zero(out, len);
    return ok;
}

bool slip39_decrypt(const Slip39Secret &s, const char *passphrase, uint8_t *out) {
    return feistel(s.ems, s.len, passphrase, s.exp, s.id, s.ext, true, out);
}

// ---------------------------------------------------------------- split
// The random values a split needs, from the caller's seed: HMAC-SHA256(seed, "goldfish slip39" || counter).
struct Stream {
    const uint8_t *seed;
    uint32_t counter;
    uint8_t block[32];
    size_t used = 32;
    void bytes(uint8_t *out, size_t n) {
        while (n--) {
            if (used == 32) {
                uint8_t msg[19] = {'g', 'o', 'l', 'd', 'f', 'i', 's', 'h', ' ', 's', 'l', 'i', 'p', '3', '9'};
                msg[15] = uint8_t(counter >> 24); msg[16] = uint8_t(counter >> 16);
                msg[17] = uint8_t(counter >> 8);  msg[18] = uint8_t(counter);
                counter++;
                wally_hmac_sha256(seed, 32, msg, sizeof(msg), block, sizeof(block));
                used = 0;
            }
            *out++ = block[used++];
        }
    }
};

bool slip39_split(const uint8_t *secret, size_t len, int threshold, int count, const uint8_t seed[32],
                  Slip39Share *out) {
    if ((len != 16 && len != 32) || count < 1 || count > SLIP39_MAX_SHARES || threshold < 1 || threshold > count ||
        (threshold == 1 && count > 1))   // the spec: 1-of-n would be n copies of the secret
        return false;
    Stream rng{seed, 0};
    uint8_t idb[2];
    rng.bytes(idb, 2);
    Slip39Share base = {};
    base.id = uint16_t((idb[0] << 8 | idb[1]) & 0x7FFF);
    base.ext = 1;
    base.exp = SLIP39_ITERATION_EXP;
    base.group_threshold = base.group_count = 1;   // one group: its secret is the encrypted master secret
    base.member_threshold = uint8_t(threshold);
    base.len = uint8_t(len);
    uint8_t ems[32];
    if (!feistel(secret, len, "", base.exp, base.id, base.ext, false, ems)) return false;

    for (int i = 0; i < count; i++) {
        out[i] = base;
        out[i].member_index = uint8_t(i);
    }
    if (threshold == 1) {
        memcpy(out[0].value, ems, len);
    } else {
        // Points at x = 0..t-3 random, at 254 the digest (and more random), at
        // 255 the secret: the polynomial through them gives the other shares.
        uint8_t xs[16], digest_share[32];
        const uint8_t *ys[16];
        int k = 0;
        for (int i = 0; i < threshold - 2; i++, k++) {
            rng.bytes(out[i].value, len);
            xs[k] = uint8_t(i);
            ys[k] = out[i].value;
        }
        rng.bytes(digest_share + DIGEST_LEN, len - DIGEST_LEN);
        digest(digest_share + DIGEST_LEN, len - DIGEST_LEN, ems, len, digest_share);
        xs[k] = DIGEST_INDEX; ys[k++] = digest_share;
        xs[k] = SECRET_INDEX; ys[k++] = ems;
        for (int i = threshold - 2; i < count; i++) interpolate(xs, ys, k, len, uint8_t(i), out[i].value);
        secure_zero(digest_share, sizeof(digest_share));
    }
    secure_zero(ems, sizeof(ems));
    secure_zero(rng.block, sizeof(rng.block));
    return true;
}
