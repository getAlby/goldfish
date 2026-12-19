// Board entry point: brings up the display and touch, then runs the shared UI.
#include <Arduino.h>
#include <lvgl.h>
#include <hardware/resets.h>
#include <hardware/sha256.h>
#include "display.h"
#include "touch.h"
#include "../app/ui.h"

void platform_reboot_to_bootloader() { rp2040.rebootToBootloader(); }

// SHRINCS signing hashes on the RP2350's SHA-256 accelerator (shrincs.h),
// about 3x faster than software. It always starts from the SHA-256 IV.
// `blocks` is word-aligned (hw_buf in lib/slhdsa); anything else is copied.
extern "C" bool __attribute__((optimize("O2"))) platform_sha256_blocks(const uint8_t *blocks, size_t n_blocks,
                                                                       uint8_t *out) {
    static bool up;
    if (!up) {
        reset_unreset_block_num_wait_blocking(RESET_SHA256);
        sha256_set_bswap(true);
        up = true;
    }
    sha256_start();
    bool aligned = ((uintptr_t)blocks & 3) == 0;
    for (size_t b = 0; b < n_blocks; b++) {
        sha256_wait_ready_blocking();
        const uint8_t *p = blocks + 64 * b;
        for (int i = 0; i < 16; i++) {
            uint32_t w;
            if (aligned) w = ((const uint32_t *)p)[i];
            else memcpy(&w, p + 4 * i, 4);
            sha256_put_word(w);
        }
    }
    sha256_wait_valid_blocking();
    sha256_result_t r;
    sha256_get_result(&r, SHA256_BIG_ENDIAN);
    memcpy(out, r.bytes, 32);
    return true;
}

// The second core does one thing: its half of reading a word
// (platform_parallel in word_reader.h). Otherwise it sleeps in WFE.
static void (*volatile core1_fn)(void *);
static void *volatile core1_arg;

void platform_parallel(void (*fn)(void *), void *a, void *b) {
    core1_arg = a;
    __dmb();
    core1_fn = fn;
    __sev();
    fn(b);
    while (core1_fn) __wfe();
    __dmb();   // core1's writes before ours from here
}

// Its own stack (8 KB, from the heap): the default one sits in the scratch RAM
// that core 0's stack otherwise has to itself (8 KB, not 4).
bool core1_separate_stack = true;

void setup1() {}

void loop1() {
    while (!core1_fn) __wfe();
    __dmb();
    core1_fn(core1_arg);
    __dmb();
    core1_fn = nullptr;
    __sev();
}

void setup() {
    lv_init();
    lv_tick_set_cb([]() -> uint32_t { return millis(); });
    display_init();
    touch_init();
    ui_build();
}

void loop() {
    uint32_t wait = lv_timer_handler();
    delay(wait < 5 ? wait : 5);
}
