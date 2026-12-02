// Board entry point: brings up the display and touch, then runs the shared UI.
#include <Arduino.h>
#include <lvgl.h>
#include <hardware/dma.h>
#include <hardware/sync.h>
#include <pico/bootrom.h>
#include <pico/multicore.h>
#include "display.h"
#include "touch.h"
#include "../app/ui.h"

// Reset doesn't clear SRAM, and the bootloader puts the board on USB: zero all
// of it first (old stack frames below the stack pointer too), so nothing a
// scan or a Forget left behind is there to read. Core 1 and DMA are stopped so
// nothing writes after the wipe, and the ROM's reboot is looked up before it,
// since SDK code copied to RAM goes with it.
void __attribute__((noinline)) platform_reboot_to_bootloader() {
    multicore_reset_core1();
    save_and_disable_interrupts();
    dma_hw->abort = (1u << NUM_DMA_CHANNELS) - 1;
    while (dma_hw->abort) {}
    rom_reboot_fn reboot = (rom_reboot_fn)rom_func_lookup_inline(ROM_FUNC_REBOOT);
    uint32_t *sp;
    __asm volatile("mov %0, sp" : "=r"(sp));
    for (volatile uint32_t *p = (volatile uint32_t *)SRAM_BASE; p < sp; p++) *p = 0;
    // BOOT_TYPE_BOOTSEL is REBOOT2_FLAG_REBOOT_TYPE_BOOTSEL; 0x100 is
    // REBOOT2_FLAG_NO_RETURN_ON_SUCCESS (boot/picoboot_constants.h, not on the include path)
    reboot(BOOT_TYPE_BOOTSEL | 0x100, 10, 0, 0);
    while (1) {}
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
