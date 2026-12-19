// Baseline gray JPEG encoder for the simulator: see jpeg_gray.h.
#include "jpeg_gray.h"
#include <math.h>
#include <string.h>

static const uint8_t ZIGZAG[64] = {0,  1,  8,  16, 9,  2,  3,  10, 17, 24, 32, 25, 18, 11, 4,  5,
                                   12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6,  7,  14, 21, 28,
                                   35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
                                   58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63};
// the luminance table of the JPEG standard (Annex K.1), natural order
static const uint8_t LUMA[64] = {16, 11, 10, 16, 24,  40,  51,  61,  12, 12, 14, 19, 26,  58,  60,  55,
                                 14, 13, 16, 24, 40,  57,  69,  56,  14, 17, 22, 29, 51,  87,  80,  62,
                                 18, 22, 37, 56, 68,  109, 103, 77,  24, 35, 55, 64, 81,  104, 113, 92,
                                 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99};
// the luminance Huffman tables of the JPEG standard (Annex K.3)
static const uint8_t DC_BITS[16] = {0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0};
static const uint8_t DC_VALS[12] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};
static const uint8_t AC_BITS[16] = {0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7d};
static const uint8_t AC_VALS[162] = {
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14,
    0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0, 0x24, 0x33, 0x62, 0x72, 0x82, 0x09,
    0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a,
    0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65,
    0x66, 0x67, 0x68, 0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88,
    0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7, 0xa8, 0xa9,
    0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca,
    0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea,
    0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9, 0xfa};

typedef struct {
    uint8_t *out;
    size_t cap, n;
    uint32_t acc;   // bits not written yet, in the low `bits` bits
    int bits;
    int full;       // out ran out of room
    uint16_t dc_code[12], ac_code[256];
    uint8_t dc_len[12], ac_len[256];
} enc;

static void byte(enc *e, uint8_t b) {
    if (e->n < e->cap) e->out[e->n++] = b;
    else e->full = 1;
}
static void word(enc *e, int v) { byte(e, (uint8_t)(v >> 8)); byte(e, (uint8_t)v); }

static void put(enc *e, uint32_t code, int len) {
    e->acc = (e->acc << len) | (code & ((1u << len) - 1));
    e->bits += len;
    while (e->bits >= 8) {
        const uint8_t b = (uint8_t)(e->acc >> (e->bits - 8));
        byte(e, b);
        if (b == 0xFF) byte(e, 0);   // byte stuffing
        e->bits -= 8;
    }
}
// the last byte filled with 1 bits (before a restart marker or the end)
static void flush(enc *e) {
    if (e->bits) put(e, 0x7F, 8 - e->bits);
    e->acc = 0;
}

// canonical codes from the table's code counts by length
static void codes(const uint8_t bits[16], const uint8_t *vals, uint16_t *code, uint8_t *len) {
    int k = 0;
    uint16_t c = 0;
    for (int l = 1; l <= 16; l++, c <<= 1)
        for (int i = 0; i < bits[l - 1]; i++, k++) code[vals[k]] = c++, len[vals[k]] = (uint8_t)l;
}

static void dht(enc *e, int cls, const uint8_t bits[16], const uint8_t *vals, int nvals) {
    word(e, 0xFFC4);
    word(e, 2 + 1 + 16 + nvals);
    byte(e, (uint8_t)(cls << 4));
    for (int i = 0; i < 16; i++) byte(e, bits[i]);
    for (int i = 0; i < nvals; i++) byte(e, vals[i]);
}

// size category of v and its bits (negative values as v - 1 in that many bits)
static int category(int v) {
    int a = v < 0 ? -v : v, c = 0;
    while (a) c++, a >>= 1;
    return c;
}

static void block(enc *e, const float f[64], const uint8_t q[64], int *dc) {
    static float cs[8][8];
    static int ready;
    if (!ready) {
        for (int u = 0; u < 8; u++)
            for (int x = 0; x < 8; x++)
                cs[u][x] = (float)((u ? sqrt(0.25) : sqrt(0.125)) * cos((2 * x + 1) * u * M_PI / 16));
        ready = 1;
    }
    float t[64];
    for (int y = 0; y < 8; y++)   // rows, then columns
        for (int u = 0; u < 8; u++) {
            float s = 0;
            for (int x = 0; x < 8; x++) s += cs[u][x] * f[y * 8 + x];
            t[y * 8 + u] = s;
        }
    int z[64];
    for (int v = 0; v < 8; v++)
        for (int u = 0; u < 8; u++) {
            float s = 0;
            for (int y = 0; y < 8; y++) s += cs[v][y] * t[y * 8 + u];
            z[v * 8 + u] = (int)lroundf(s / q[v * 8 + u]);
        }
    const int diff = z[0] - *dc, c = category(diff);
    *dc = z[0];
    put(e, e->dc_code[c], e->dc_len[c]);
    if (c) put(e, (uint32_t)(diff < 0 ? diff - 1 : diff), c);
    int run = 0;
    for (int k = 1; k < 64; k++) {
        const int v = z[ZIGZAG[k]];
        if (!v) { run++; continue; }
        while (run > 15) put(e, e->ac_code[0xF0], e->ac_len[0xF0]), run -= 16;
        const int s = category(v), sym = (run << 4) | s;
        put(e, e->ac_code[sym], e->ac_len[sym]);
        put(e, (uint32_t)(v < 0 ? v - 1 : v), s);
        run = 0;
    }
    if (run) put(e, e->ac_code[0], e->ac_len[0]);   // end of block
}

size_t jpeg_gray_encode(const uint8_t *px, int w, int h, int stride, int quality, uint8_t *out, size_t cap) {
    enc e;
    memset(&e, 0, sizeof(e));
    e.out = out;
    e.cap = cap;
    codes(DC_BITS, DC_VALS, e.dc_code, e.dc_len);
    codes(AC_BITS, AC_VALS, e.ac_code, e.ac_len);
    if (quality < 1) quality = 1;
    if (quality > 100) quality = 100;
    const int scale = quality < 50 ? 5000 / quality : 200 - 2 * quality;   // libjpeg's quality scaling
    uint8_t q[64];
    for (int i = 0; i < 64; i++) {
        const int v = (LUMA[i] * scale + 50) / 100;
        q[i] = (uint8_t)(v < 1 ? 1 : v > 255 ? 255 : v);
    }
    const int bw = (w + 7) / 8, bh = (h + 7) / 8;
    word(&e, 0xFFD8);                                  // SOI
    word(&e, 0xFFDB), word(&e, 67), byte(&e, 0);       // DQT, table 0, 8-bit
    for (int k = 0; k < 64; k++) byte(&e, q[ZIGZAG[k]]);
    word(&e, 0xFFC0), word(&e, 11), byte(&e, 8);       // SOF0: 8 bits, one component
    word(&e, h), word(&e, w), byte(&e, 1);
    byte(&e, 1), byte(&e, 0x11), byte(&e, 0);          // component 1, 1x1, table 0
    dht(&e, 0, DC_BITS, DC_VALS, 12);
    dht(&e, 1, AC_BITS, AC_VALS, 162);
    word(&e, 0xFFDD), word(&e, 4), word(&e, bw);       // DRI: a restart interval of one row of blocks
    word(&e, 0xFFDA), word(&e, 8), byte(&e, 1);        // SOS
    byte(&e, 1), byte(&e, 0x00), byte(&e, 0), byte(&e, 63), byte(&e, 0);
    for (int by = 0; by < bh; by++) {
        int dc = 0;
        for (int bx = 0; bx < bw; bx++) {
            float f[64];
            for (int y = 0; y < 8; y++)
                for (int x = 0; x < 8; x++) {   // edge pixels repeated past the picture's sides
                    const int sy = by * 8 + y < h ? by * 8 + y : h - 1, sx = bx * 8 + x < w ? bx * 8 + x : w - 1;
                    f[y * 8 + x] = (float)px[(size_t)sy * stride + sx] - 128.0f;
                }
            block(&e, f, q, &dc);
        }
        flush(&e);
        if (by + 1 < bh) word(&e, 0xFFD0 + (by & 7));   // RSTn
    }
    word(&e, 0xFFD9);   // EOI
    return e.full ? 0 : e.n;
}
