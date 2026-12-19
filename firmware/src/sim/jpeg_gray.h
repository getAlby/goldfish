#pragma once
// A small baseline JPEG encoder for gray pictures, in the simulator only: it stands in for the board camera's own
// JPEG output (the OV5640 encodes its pictures), so that the Haller reading in the simulator takes its picture as the
// board will, through src/haller/jpeg_rows.c. Standard luminance tables scaled by quality as libjpeg does, standard
// Huffman tables, one restart marker after every row of 8x8 blocks (any band of rows can then be decoded on its own).
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

// Encodes w x h gray pixels (rows `stride` bytes apart) at quality 1-100 into out (cap bytes). Returns the size of
// the JPEG, or 0 if it doesn't fit in cap.
size_t jpeg_gray_encode(const uint8_t *pixels, int w, int h, int stride, int quality, uint8_t *out, size_t cap);

#ifdef __cplusplus
}
#endif
