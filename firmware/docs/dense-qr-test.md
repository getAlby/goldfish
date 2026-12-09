# Dense animated QR: can a webcam read it off the board?

Measured 2026-12-07 on one real board (Waveshare RP2350-Touch-LCD-2) and one
webcam (Logitech C920). Question: post-quantum signatures (stateless SHRINCS,
5,777 bytes per input) make a signed PSBT kilobytes long. Can the board's 2"
screen send that as an animated UR QR code with bigger fragments, and how fast?

The tools named below (the `denseqr` test firmware in `src/denseqr`, the
`dense_qr/` scripts and raw results, and Dove's `examples/scan_time.rs`) were
removed before merging; they are in the commits of PR #325 (last one with them:
`7279461`).

**Short answer:** yes. Every fragment size up to the firmware's 256-byte
maximum (a 69×69 code at 2 px per module) was read on every frame shown, once
the webcam's focus and exposure were set for the screen. The webcam was never
the limit; the board's frame rate and UR's fountain coding are. One signature
(5.8 KB) arrives in **8–10 s** at today's frame timing and **6–8 s** at
150/200 ms; 16 KB in **23–38 s** and **19–28 s**.

## Setup

- **Board:** `denseqr` test firmware (`src/denseqr`, env `denseqr`, not the
  signer), which animates a fixed pseudo-random payload as `UR:CRYPTO-PSBT`
  parts drawn exactly like the Signed screen's full-screen view (204 px canvas
  in a 240 px white square, alphanumeric mode, smallest version, whole-pixel
  module scale) with `app/ur.cpp`'s encoder. Fragment size, frame timing, ECC
  level and backlight are set over USB serial; it reports each frame it draws.
  Backlight 100 %, ECC L unless said otherwise.
- **Camera:** C920 at **about 6 cm** from the screen (lens to glass, estimated
  by hand), board propped still, facing the camera straight on, indoor light.
  MJPEG 1920×1080 (and 1280×720 for the Dove-like runs), ~23–30 fps.
  Autofocus off, **`focus_absolute=85`**; auto exposure off,
  **`exposure_time_absolute=20`** (the camera reports 19).
- **Reader:** `dense_qr/dense_qr_read.py`: zxing-cpp 3.1.1 (Dove reads with
  rxing, a port of the same ZXing), then the bc-ur reference decoder the e2e
  tests vendor. The 1080p runs retry a frame that doesn't decode once more,
  upscaled 2× with an unsharp mask (`--sharpen`); the 720p runs don't. Frames
  are decoded in memory and never saved; the pictures below are crops around
  the decoded code. Each trial joins the animation 1–4 s after it starts, as a
  user would, and ends when the message is complete and matches the payload.
- Raw results: `dense_qr/results/series3.jsonl`; the run: `dense_qr/series3.sh`.

| 91 B: 49×49 at 4 px | 256 B: 69×69 at 2 px |
|---|---|
| ![](dense-qr/snap_91.png) | ![](dense-qr/snap_256.png) |

## Results

Every row: catch rate 1.0 (every frame the board showed was decoded; a few
rows read slightly above 1 because a frame on screen when a trial started
counts as read but not as shown). Two trials each; the spread is where in the
animation the scan joined, not missed frames.

### Fragment size, today's timing (250/350 ms, 3.3 frames/s shown)

| Fragment | QR | 5.8 KB: parts, time | 16 KB: parts, time |
|---|---|---|---|
| 30 B | 37×37, 5 px | 194 parts: **~132 s** (computed) | 547 parts: **~421 s** (computed) |
| 46 B | 37×37, 5 px | 3 KB, 66 parts: 22–38 s | — |
| 91 B | 49×49, 4 px | 64 parts: **23–41 s** | 181 parts: ~108 s (computed) |
| 130 B | 53×53, 3 px | — | 127 parts: 42–91 s |
| 150 B | 57×57, 3 px | 39 parts: **14–21 s** | 110 parts: **36–72 s** |
| 200 B | 61×61, 3 px | 30 parts: **10–14 s** | 82 parts: **28–61 s** |
| 256 B | 69×69, 2 px | 23 parts: **8–10 s** | 65 parts: **23–38 s** |

30 B was measured with a 3 KB message (101 parts: 34–61 s, every frame read).
The encoder takes at most 128 fragments (`UR_MAX_FRAGMENTS`), so 5.8 KB at
30 B and 16 KB below 130 B can't be shown; the times marked "computed" are
the median frames the bc-ur reference coder needs at a catch rate of 1.0
(`dense_qr_read.py sim`), times 0.3 s. The same computation gives 35 s for
5.8 KB at 91 B (measured 23–41), 9 s at 256 B (measured 8–10) and 34 s for
16 KB at 256 B (measured 23–38).

### Faster frame timing (1080p)

| Asked (ms) | Fragment | Shown, frames/s | 5.8 KB | 16 KB |
|---|---|---|---|---|
| 150/200 | 150 B | 5.4 | 8–12 s | — |
| 150/200 | 256 B | 4.7 | **6–8 s** | **19–28 s** |
| 100/130 | 150 B | 6.0 | 9–12 s | — |
| 100/130 | 256 B | 4.6 | 6–8 s | 19–28 s |
| 60/80 | 150 B | 6.0 | 9–12 s | — |
| 60/80 | 256 B | 4.6 | 6–8 s | 19–28 s |

The webcam still caught every frame. The board sets the ceiling: drawing a
frame (UR encode, QR encode with automatic mask choice, screen refresh) takes
up to ~165 ms, so a 256-byte frame can't be shown faster than ~4.7 a second
and a 150-byte one ~6, whatever period is asked for.

### Dove-like: 1280×720, no sharpening, 250/350 ms

| Fragment | 5.8 KB |
|---|---|
| 91 B (4 px) | 23–41 s |
| 150 B (3 px) | 14–21 s |
| 256 B (2 px) | 8–10 s |

Same as 1080p: with the camera focused, 720p resolves 2 px modules at 6 cm
without help.

## What made it work, and what didn't

- **Focus is everything.** `focus_absolute=250` (qrcam's value, the C920's
  nearest) read nothing at this distance, not even 91 B. A sweep in one open
  stream (`dense_qr_read.py sweep`) found 91 B readable at focus 50–110 and
  256 B at 70–90. Before the sweep, 3 px and 2 px codes read zero and 3 px
  looked like a hard limit; it wasn't.
- **Exposure must be low.** The screen is a light source: at exposure ≥ 45
  the white blooms over the modules and nothing decodes; 15–30 works. qrcam's
  200 and the camera's auto exposure (metering the room) both overexpose.
- Settings must be applied after the video stream opens, and read back:
  set before, they didn't stick on this camera.
- Sharpening rescued 3 px codes while the focus was wrong; with the right
  focus it wasn't needed (720p runs).
- Not varied or not tested: distance and angle beyond the one placement, a
  board held in the hand, ECC levels above L (one check: ECC M at 60 B read),
  backlight below 100 % at the right focus, other webcams, Sparrow, and Dove
  itself.

## Where a frame's time goes

Measured 2026-12-07 on the board with `denseqr` (`m <mask>` picks the QR mask,
each frame reports its stages in µs; `dense_qr/frame_time.py`, raw numbers in
`dense_qr/results/frame_time.json`). 204 px canvas, ECC L, median of 14
frames.

| Fragment | UR encode | QR encode, automatic mask | QR encode, fixed mask | Pixels | Screen refresh | Frame, automatic | Frame, fixed |
|---|---|---|---|---|---|---|---|
| 30 B | 0.3 ms | 43 ms | 5.6 ms | 17 ms | 49 ms | 109 ms | 72 ms |
| 91 B | 0.4 ms | 75 ms | 9.0 ms | 19 ms | 49 ms | 143 ms | 77 ms |
| 150 B | 0.5 ms | 101 ms | 10.8 ms | 15 ms | 49 ms | 165 ms | 75 ms |
| 256 B | 0.7 ms | 153 ms | 19.1 ms | 9 ms | 49 ms | 212 ms | 78 ms |

The automatic mask choice (`qrcodegen_Mask_AUTO`: the code built and scored
with all 8 masks) is most of a dense frame: 153 of 212 ms at 256 B. Any one
fixed mask takes the same ~19 ms, so a 256-byte frame could be drawn in
~80 ms (about 12 a second, against 4.7). The screen refresh is a flat 49 ms.
Not yet measured: whether a webcam reads fixed-mask frames as reliably (the
automatic choice avoids patterns that look like finder patterns and big
blocks of one colour).

## Sparrow and Dove (2026-12-07)

Same board (`denseqr`), C920, 5.8 KB, one trial each for Sparrow.

**Sparrow** (signet test instance, its 480p feed, autofocus and auto
exposure as it leaves them, board held by hand at whatever distance read):

| Fragment | Timing, mask | Time |
|---|---|---|
| 91 B (49×49, 4 px) | 250/350 ms, automatic | ~50 s |
| 150 B (57×57, 3 px) | 250/350 ms, automatic | ~30 s |
| 256 B (69×69, 2 px) | 250/350 ms, automatic | ~20 s |
| 256 B | 150/200 ms, automatic (4.7 frames/s shown) | ~15 s |
| 256 B | 150/200 ms, mask 0 (5.7 frames/s) | ~12 s |
| 256 B | 100/130 ms, mask 0 (8.6 frames/s) | ~15 s |
| 256 B, a second session, board held in the hand | 150/200 ms, mask 0 | ~20 s |

Sparrow reads 2 px modules even at 480p; frames shorter than its 200 ms
sampling make it slower again. A fixed mask read as well as the automatic
one.

**Dove** (`companion/src-tauri/examples/scan_time.rs`: Dove's camera code and
the `ur` crate's decoder, board propped in front of the webcam, 256 B, mask 0,
150/200 ms):

| Dove | Time |
|---|---|
| before (camera as it was: autofocus, auto exposure) | nothing read in 90 s (2 trials) |
| focus search stopping at the first focus that reads | 6.8–17.3 s (9 trials) |
| climbing to the focus where most frames read, first scan | 12.9 s |
| later scans, starting at the remembered focus | 6.9–10.2 s, median 7.9 s (5 trials) |
| the Dove app, board held in the hand, first scan | ~15 s (one trial, timed by hand) |

The first focus that reads is often at the edge of the sharp range: at focus
100 one camera frame in 10 read, at 120 seven in 10. rxing decodes a 720p
frame in about 12 ms; the `ur` crate's decoder needs a median of 40 parts
for the 23 fragments (p90 49), as the reference does.

## Fountain coding

A scanner that joins an animation already past its first `count` parts (the
usual case: the screen loops) needs about **1.7–1.9× as many parts as there
are fragments** with the bc-ur reference decoder (peeling only); one that
starts at part 1 needs exactly `count`. That is most of the spread above.

## Recommendation

For multi-kilobyte signatures, Goldfish should show **256-byte fragments** (the
69×69 code at 2 px on the full-screen view) and draw them **as fast as it can,
about 150/200 ms** (4.7 frames/s; shorter periods gain nothing because drawing
takes ~165 ms): one SHRINCS signature then arrives in about **6–8 s** and the
16 KB buffer in about **20–30 s**, against roughly 2 minutes for one signature
at today's 30-byte frames. That holds only for a wallet app that holds the
webcam at fixed focus for a close screen and low exposure, with the board
still at a few centimetres: an autofocusing, auto-exposing webcam (Sparrow
today) is unlikely to read 2 px modules, so Dove would have to set focus and
exposure itself (and let the user find the sharp distance, or sweep focus as
the test script does). Keep 30-byte frames for ordinary PSBTs, which Sparrow
reads today; going above 128 fragments would need `UR_MAX_FRAGMENTS` and the
8-bit fragment indexes in `ur.cpp` widened.
