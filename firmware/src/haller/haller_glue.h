#pragma once
// Haller-2 lite in the signer (builds with -DHALLER_READER only; see haller/README.md).
//
// Haller reads a whole handwritten page from one picture: it finds the words, reads them, and checks them against
// the fingerprint or the Word Check Code written on the page when there is one. It needs no memory of its own: during
// a reading it borrows three blocks the signer does not use then, and gives them back wiped:
//   - search: the camera's frame (the still's memory, 86,400 bytes on the board): what the reading finds on the page
//   - scratch: one block of the heap (HALLER_SCRATCH_BYTES, or HALLER_SCRATCH_MIN if the heap is split): the work of
//     one step; the largest block also holds the last step, the analysis of the words read
//   - memo: a block of the LVGL pool, free while the reading screen is all it draws (HALLER_MEMO_BYTES, else
//     HALLER_MEMO_MIN): a cache of what the networks computed; smaller is slower, down to a floor (MEMO_FLOOR, set
//     in platformio.ini) below which some pages can't be read
// plus haller_small_bytes() for the context and the model, from the caller (the LVGL pool too).
#include <stddef.h>
#include <stdint.h>
extern "C" {
#include "haller.h"
}

#define HALLER_SCRATCH_BYTES 89088   // the work of one step, and the analysis of 24 words at its end
#define HALLER_SCRATCH_MIN 75008     // the work of one step: enough for 12 words, maybe not for 24
#define HALLER_MEMO_BYTES 65536      // the cache as measured on the test pages
#define HALLER_MEMO_MIN 49152        // the floor measured: the same readings, slower

struct HallerBlock {
    uint8_t *p;
    size_t n;
};

// What a reading used of each block, for reports (search: its objects from its start plus the box table that
// grows down from its end).
struct HallerUse {
    size_t memo, scratch, search;      // used
    size_t memo_n, scratch_n, search_n;   // given
};

size_t haller_small_bytes();

// Reads the picture (w x h gray, rows contiguous) in the blocks given. small: haller_small_bytes() bytes, 16-byte
// aligned. Returns HALLER_OK and fills r (status HALLER_NOT_FOUND when no seed was found), or a HALLER_ERR_*:
// HALLER_ERR_MEMORY when the page needs more memory than this device has. Every block is wiped before it returns.
int haller_page_read(const uint8_t *pic, int w, int h, void *small, HallerBlock memo, HallerBlock search,
                     haller_progress_fn progress, void *user, haller_result *r, HallerUse *use);

// Platform hook: the reading's progress, after the screen is drawn (the simulator's SIM_SHOTS takes a screenshot);
// a weak no-op elsewhere.
void platform_haller_progress(const haller_progress *p);

// The picture of word k of r, rectified, ow x oh gray bytes.
bool haller_page_word_image(const uint8_t *pic, int w, int h, const haller_result *r, int k, uint8_t *out, int ow,
                            int oh);
