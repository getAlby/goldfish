// The board's side of the Haller reading. The whole picture is not kept (480x360 bytes, more than the RAM the
// signer can lend beside the engine's blocks), so platform_camera_picture has none and the signer reads the page with
// its own word reader. A reading from camera bands needs the engine to ask for rows as it goes; not written yet.
#include <stddef.h>
#include <stdint.h>
#include <pico/time.h>
#include "../app/qrscan.h"

// The engine paces its progress calls by a monotonic clock that the board's C library lacks (HALLER_PLATFORM_CLOCK):
// the microseconds since boot.
extern "C" int64_t haller_platform_clock_us(void) { return (int64_t)time_us_64(); }

const uint8_t *platform_camera_picture(int *width, int *height) {
    *width = *height = 0;
    return nullptr;
}
