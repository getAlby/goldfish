// denseqr: a separate test firmware, never the signer. It animates a fixed
// pseudo-random "PSBT" as UR crypto-psbt parts, drawn exactly as the signer's
// Signed screen draws them (alphanumeric, smallest version, integer scale),
// so a webcam's reading of dense frames off the real screen can be measured.
// No seed, no wallet: only src/board's display and touch, app/ur.cpp's encoder.
//
// Serial protocol (lines from the PC, USB CDC):
//   c <len> <frag> <ms_a> <ms_b> <side> <ecc> <bright>
//         restart: <len> payload bytes (seeded by len, see payload()), <frag>
//         bytes per fragment, frames shown <ms_a> and <ms_b> ms in turn, QR
//         canvas <side> px square (165 = the card, 204 = the full-screen view,
//         240 = the screen's width), ECC 0..3 (L, M, Q, H), backlight 0..100
//   m <mask>  QR mask: -1 automatic (the signer's choice), 0..7 fixed
//   b     reboot to the BOOT drive
// Reports:
//   GFD cfg <len> <frag> <count> <modules> <scale>     after each c
//   GFD f <seq> <t_ms> <enc_ms> <ur_us> <qr_us> <px_us> <refr_us>   each frame, when drawn
#include <Arduino.h>
#include <lvgl.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include "src/libs/qrcode/qrcodegen.h"
#include "../board/display.h"
#include "../board/touch.h"
#include "../app/ur.h"

void platform_backlight(int percent);

constexpr int W = 240, H = 320, MAX_SIDE = 240;
static uint8_t payload_buf[UR_MAX_MESSAGE];
static size_t cfg_len = 5800, cfg_frag = 91;
static int cfg_ms_a = 250, cfg_ms_b = 350, cfg_side = 204, cfg_ecc = 0, cfg_bright = 100, cfg_mask = -1;
static uint32_t t_qr, t_px;
static uint32_t checksum, seq;
static lv_obj_t *sq, *canvas, *info;
static lv_timer_t *timer;
alignas(4) static uint8_t buf_data[LV_DRAW_BUF_SIZE(MAX_SIDE, MAX_SIDE, LV_COLOR_FORMAT_I1)];
static lv_draw_buf_t buf;

// Same bytes on the host (dense_qr_read.py): a 32-bit LCG seeded by the length.
static void payload(size_t n) {
    uint32_t x = uint32_t(n);
    for (size_t i = 0; i < n; i++) {
        x = x * 1103515245u + 12345u;
        payload_buf[i] = uint8_t(x >> 16);
    }
}

static int last_modules, last_scale;

// ui.cpp's qr_set, with the ECC level as a parameter.
static void draw(const char *s) {
    static uint8_t qr[qrcodegen_BUFFER_LEN_MAX], tmp[qrcodegen_BUFFER_LEN_MAX];
    uint8_t *px = buf.data + 8;
    uint32_t stride = buf.header.stride;
    int side = buf.header.w;
    memset(px, 0, stride * side);
    uint32_t t0 = micros();
    bool ok = qrcodegen_encodeText(s, tmp, qr, qrcodegen_Ecc(cfg_ecc), qrcodegen_VERSION_MIN, qrcodegen_VERSION_MAX,
                                   qrcodegen_Mask(cfg_mask), false);
    t_qr = micros() - t0;
    t0 = micros();
    if (ok) {
        int n = qrcodegen_getSize(qr), scale = side / n, off = (side - n * scale) / 2;
        last_modules = n;
        last_scale = scale;
        for (int y = 0; y < n * scale; y++)
            for (int x = 0; x < n * scale; x++)
                if (qrcodegen_getModule(qr, x / scale, y / scale))
                    px[(off + y) * stride + ((off + x) >> 3)] |= 0x80 >> ((off + x) & 7);
    } else {
        last_modules = last_scale = 0;
    }
    t_px = micros() - t0;
    lv_image_cache_drop(&buf);
    lv_obj_invalidate(canvas);
}

static void tick(lv_timer_t *) {
    static char part[600];
    seq++;
    uint32_t t0 = millis(), u0 = micros();
    size_t n = ur_encode_part(payload_buf, cfg_len, cfg_frag, seq, checksum, part, sizeof(part));
    uint32_t t_ur = micros() - u0;
    t_qr = t_px = 0;
    if (n) draw(part);
    uint32_t enc = millis() - t0;
    u0 = micros();
    lv_refr_now(nullptr);   // on screen now, so the reported time is when it shows
    uint32_t t_refr = micros() - u0;
    Serial.printf("GFD f %lu %lu %lu %lu %lu %lu %lu\n", (unsigned long)seq, (unsigned long)millis(),
                  (unsigned long)enc, (unsigned long)t_ur, (unsigned long)t_qr, (unsigned long)t_px,
                  (unsigned long)t_refr);
    lv_timer_set_period(timer, seq & 1 ? cfg_ms_a : cfg_ms_b);
}

static void restart() {
    payload(cfg_len);
    checksum = ur_checksum(payload_buf, cfg_len);
    seq = 0;
    if (canvas) lv_obj_delete(canvas);
    lv_draw_buf_init(&buf, cfg_side, cfg_side, LV_COLOR_FORMAT_I1, LV_STRIDE_AUTO, buf_data, sizeof(buf_data));
    lv_draw_buf_set_flag(&buf, LV_IMAGE_FLAGS_MODIFIABLE);
    canvas = lv_canvas_create(sq);
    lv_canvas_set_draw_buf(canvas, &buf);
    lv_canvas_set_palette(canvas, 0, lv_color_to_32(lv_color_white(), LV_OPA_COVER));
    lv_canvas_set_palette(canvas, 1, lv_color_to_32(lv_color_black(), LV_OPA_COVER));
    lv_obj_center(canvas);
    platform_backlight(cfg_bright);
    size_t count = ur_part_count(cfg_len, cfg_frag);
    tick(nullptr);
    lv_label_set_text_fmt(info, "denseqr test  %u B / %u B  %u parts\n%dx%d mod @%d px  ECC %d  %d/%d ms",
                          unsigned(cfg_len), unsigned(cfg_frag), unsigned(count), last_modules, last_modules,
                          last_scale, cfg_ecc, cfg_ms_a, cfg_ms_b);
    Serial.printf("GFD cfg %u %u %u %d %d\n", unsigned(cfg_len), unsigned(cfg_frag), unsigned(count), last_modules,
                  last_scale);
}

static char line[96];
static int line_n;

static void serial_in() {
    while (Serial.available()) {
        int c = Serial.read();
        if (c != '\n' && c != '\r') {
            if (line_n < (int)sizeof(line) - 1) line[line_n++] = char(c);
            continue;
        }
        line[line_n] = 0;
        line_n = 0;
        if (!strcmp(line, "b")) rp2040.rebootToBootloader();
        else if (!strncmp(line, "m ", 2)) {
            int m = atoi(line + 2);
            if (m >= -1 && m <= 7) { cfg_mask = m; restart(); }
        }
        else if (!strncmp(line, "c ", 2)) {
            unsigned len, frag;
            int a, b, side, ecc, br;
            if (sscanf(line + 2, "%u %u %d %d %d %d %d", &len, &frag, &a, &b, &side, &ecc, &br) == 7 &&
                len >= 1 && len <= sizeof(payload_buf) && frag >= 10 && frag <= 256 && side >= 33 &&
                side <= MAX_SIDE && ecc >= 0 && ecc <= 3) {
                cfg_len = len; cfg_frag = frag; cfg_ms_a = a; cfg_ms_b = b;
                cfg_side = side; cfg_ecc = ecc; cfg_bright = br;
                restart();
            } else {
                Serial.printf("GFD err %s\n", line);
            }
        }
    }
}

void setup() {
    Serial.begin(115200);
    lv_init();
    lv_tick_set_cb([]() -> uint32_t { return millis(); });
    display_init();
    touch_init();
    lv_obj_t *scr = lv_screen_active();
    lv_obj_set_style_bg_color(scr, lv_color_black(), 0);
    sq = lv_obj_create(scr);   // the light quiet zone, as the signer's full-screen view
    lv_obj_remove_style_all(sq);
    lv_obj_set_size(sq, W, W);
    lv_obj_set_style_bg_color(sq, lv_color_white(), 0);
    lv_obj_set_style_bg_opa(sq, LV_OPA_COVER, 0);
    lv_obj_center(sq);
    info = lv_label_create(scr);
    lv_obj_set_style_text_color(info, lv_color_hex(0xA0A0A0), 0);
    lv_obj_set_pos(info, 4, 2);
    timer = lv_timer_create(tick, 300, nullptr);
    restart();
}

void loop() {
    serial_in();
    uint32_t wait = lv_timer_handler();
    delay(wait < 5 ? wait : 5);
}
