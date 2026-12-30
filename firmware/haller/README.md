# Haller-2 lite on Goldfish (experimental)

[Haller](https://github.com/haller-project/haller) reads handwritten BIP39 seed words from a picture taken by the
camera of a signing device: it finds the words on the page, reads them, and can check the result against a
fingerprint or a Word Check Code written on the same page. Haller-2 is its current model. Goldfish already reads
handwritten words with its own word reader; this folder and `lib/haller/` are an experiment to see whether Haller-2
can run on the Goldfish board (Waveshare RP2350-Touch-LCD-2: RP2350A, 520 KB of SRAM, no PSRAM, 16 MB of flash).

"Haller-2 lite" is Haller-2 with 8-bit integer networks and memory-saving options in the engine, so that it fits
in the memory a microcontroller can spare. The signer firmware does not use it: the Goldfish word reader is
unchanged and the signer builds to the same binary as before. Two extra build environments, `sim_haller` and
`rp2350_haller`, build Goldfish with Haller reading the page (below). It is proposed to the Goldfish project as a
draft pull request; nothing is merged.

## Status

On a real board only the networks have run so far, in the self test (`haller/selftest/`), with the same output hashes
as `haller/selftest/expected.txt`; the full reading of this firmware has not. Where each statement comes from:

- **Same bits on the computer and on a Cortex-M33** (tested here, `haller/selftest/`): the 8-bit detector and
  reader give the same output bits on a computer and on an emulated Cortex-M33 (QEMU, machine `mps2-an505`, with the
  memory map of the RP2350), on one core and with the work split in two halves as the two cores of the board would
  do. The self test feeds pseudo-random pictures and strips: it shows that the bits match, not how well Haller reads.
  The detector takes the picture one row at a time from a callback, as a camera would deliver it, and holds only its
  own work area (about 61 KB at the board's picture size).
- **Accuracy** (measured on my test sets with the desktop build of the same engine; these results are not
  published yet): the memory-saving options give the same readings, page for page, as the engine without them. The
  8-bit networks and the board's smaller picture keep the number of seeds read exactly within about 1 % of the full
  engine, and no wrong seed was ever marked "Verified" (Verified: the words agree with the fingerprint
  written on the page). The evaluation of the full Haller-2 engine is published with the
  [haller-2 release](https://github.com/haller-project/haller/releases/tag/haller-2) (`EVALUATION.md`).
- **Time to read a page**: not measured for this version. My earlier estimate from the emulator (11 to 15 s for a
  24-word page) was too low.
- **Memory** (measured with the engine's memory counters on my test sets, and in the simulator): Haller needs no
  memory of its own. During a reading it borrows three blocks that Goldfish does not use at that time, and wipes them
  before it gives them back:
  - the camera frame (86,400 bytes), for what the reading finds on the page: 67 KB on a typical page, 81 KB for
    99 % of the pages, 106 KB at most. The frame alone holds 99.5 % of the pages of my test sets; 128 KB would hold
    all of them. A page that needs more stops with a clear error, never with a wrong reading. At the end of a
    reading, once what it found is no longer needed, the frame also holds the analysis of the words read (about
    74 KB for 24 words);
  - one block of the heap, for the work of one step (75,008 bytes);
  - the scan buffers after the picture's JPEG, as one block: the rest of the animated-QR decoder's memory, the
    preview, the motion reference and the word strip, kept next to each other in the builds with Haller and used
    by no screen during a reading (93,928 bytes in all; 52 KB for the cache with the largest JPEG, 67 KB with a
    typical one). It holds a cache of the network outputs. The cache changes only the work, never the reading: on
    my test sets every page reads the same with 43,200, 52,048, 65,536 and 93,936 bytes. Against the preview alone
    (43,200 bytes, what the cache was before), the reader network reads 14 % fewer columns at 64 KB and 20 % fewer
    at 94 KB; at 52 KB, the case of the largest JPEG, about as many (7 % more columns, 1 % fewer runs). With its
    table of 32 entries the floor is 36 KB, below which some pages fail. The idea of lending all of these buffers
    comes from Andreas Griffin.

- **The picture** (measured in the simulator): the engine never holds the whole 480 x 360 picture (172,800 bytes).
  It asks for rows as it needs them, 16 at a time, and keeps the last ones in a band of 32 rows (15,360 bytes). The
  picture is kept as a gray JPEG of quality 90 with a restart marker after every row of 8 x 8 blocks, so any band
  is decoded on its own (`src/haller/jpeg_rows.c`, with TJpgDec; a lookup table of the Huffman codes of up to 6
  bits speeds it up within the decoder's 4 KB of work and changes no pixel). That JPEG is made once, before the
  reading, from
  the camera's own JPEG (color YCbCr 4:2:2 on the OV5640, which writes no restart markers), held in the camera
  frame: one pass decodes its luma a row of MCUs at a time and encodes it again (`src/haller/jpeg_regray.c`,
  `src/haller/jpeg_gray.c`), with about 9 KB of work from the LVGL pool (decoder 3 KB, encoder and state 5.3 KB,
  one row of MCUs 3.8 KB; 13 KB are lent), given back before the reading. The gray JPEG is, byte for byte, the one
  the luma decoded whole would give. On my test sets, a camera JPEG compressed once more this way reads as the gray
  JPEG alone. The JPEG goes into the memory of the animated-QR
  decoder (41,884 bytes on the board), which is idle while a seed is scanned; a page whose JPEG doesn't fit is
  encoded again at quality 80. The band and the decoder's own state (4,920 bytes) come from the LVGL pool, which
  still has about 39 KB free during the reading. On my test sets, quality 90 reads as well as the raw picture, and
  2 % of the pages need quality 80, with no loss either; no wrong seed was marked "Verified". The engine decodes
  8 to 12 pictures' worth of rows per page (3,000 to 4,000 rows on the samples, 4,500 at the median of my test
  sets, 8,700 at most on the regression pages). The reading from the rows of the JPEG is the same, bit for bit, as the reading of the same JPEG decoded
  whole, on the samples and on the 57 pictures of the engine's regression folder (53 JPEG, 4 PNG: the 56 pages its
  cases read and one more card picture), and so are the word pictures of Check words.
  In the simulator, on the three handwritten samples of `sim/samples`, the reading uses at most 84 KB of the frame,
  73 KB of the heap block and all of the cache (a cache fills by design). With three separate blocks, each of the 53
  synthetic pages then read by the engine's regression cases gives the same reading as with one large block, and none
  runs out of memory; on my test sets, a 43,200-byte cache gives the same reading as a 64 KB one on every page.
- **Reading a page in the simulator**: with `sim_haller`, Scan seed takes the picture as usual (the simulator encodes
  it as a color JPEG, as the board's camera will, of quality `SIM_CAMERA_QUALITY` (95), and the app re-encodes it;
  `SIM_HALLER_PICTURE=whole` gives the raw picture instead), Haller reads the whole page from it, then the words go to the same Check words list as with the Goldfish word reader. Words Haller
  is not sure of are shown in amber. The BIP39 checksum picks the words but vouches for nothing: in a build with
  Haller, the list has no green and no "valid seed" for it. It says "Verified" only when the fingerprint written on
  the page matches the words, and only while the list is still the words read; you still check each word. The check
  is optional only when the Word Check Code written on the page matches too. In every other case the list asks to
  check each word. The ticks beside the words are green only when the check is optional. A word's
  screen shows its own picture, whole: the pictures of a page share the camera frame, all at one height, 32 rows or
  the largest at which they fit (24 rows at the least on my test pages). A word that spans more than 144 rows of the
  page's picture is still cut. You confirm the list in all
  cases. When Haller reads
  no seed, or a page needs more memory than the device has, the screen says why and offers to type the words. The
  readings in the simulator are the same, bit for bit, as those of the engine built for a computer on the same
  picture. A JPEG is not the raw picture, so a page can read differently from it: on the regression page with a
  fingerprint after the last word, the raw picture is "Verified" and the quality-90 JPEG of the simulator reads one
  digit of the fingerprint wrong ("Not verified").
- **Not done yet**:
  - the camera's JPEG on the board (`platform_camera_jpeg` in `src/haller/board.cpp` has none yet): the OV5640's
    JPEG mode at the picture's size, into the camera frame; its quality scale and tables against those measured
    here, and the time of the re-encode on the board. Until then the board build with Haller (`rp2350_haller`)
    compiles, links (6.4 MB of flash with the weights) and keeps Goldfish's heap budget (`heap_check.py`), but falls
    back to the Goldfish word reader;
  - the fingerprint on Goldfish's own word card is written one digit per box; Haller does not read that layout, so
    a reading of that card is never "Verified";
  - tests on a real board: reading time (with the JPEG decoded 8 to 12 times per page), memory and the camera flow.

## Layout

All paths are relative to `firmware/`.

| Path | What it is |
|---|---|
| `lib/haller/native/` | the Haller engine, copied unchanged from [seedsigner-haller](https://github.com/haller-project/seedsigner-haller), branch `haller-2-lite` (`lib/haller/SOURCE`) |
| `lib/haller/library.json` | PlatformIO library: the whole engine; the env that uses it sets the engine's options (`[haller]` in `platformio.ini`) |
| `src/haller/` | the reading in Goldfish: the blocks lent to the engine, the fingerprint check, the weights in flash |
| envs `sim_haller`, `rp2350_haller` | Goldfish with Haller reading the page, in the simulator and on the board (`-DHALLER_READER`) |
| `e2e/test_haller_reading.py` | end-to-end tests of the reading in the simulator |
| `src/haller/jpeg_rows.c`, `src/haller/tjpgd/` | rows of a JPEG picture decoded on demand: the reading's picture (TJpgDec R0.03 by ChaN, as shipped with LVGL, with its grayscale output restored) |
| `src/haller/jpeg_regray.c` | the camera's JPEG re-encoded, in one pass, as the gray JPEG with restart markers that the reading takes |
| `src/haller/jpeg_gray.c` | a small baseline JPEG encoder for gray pictures, a row of blocks at a time; also the simulator's stand-in for the camera's color JPEG |
| `haller/tests/test_jpeg_regray.py` | the re-encode equals decoding the luma whole then encoding it, for 4:2:2 and 4:2:0 camera JPEGs; its work is wiped |
| `haller/tests/test_jpeg_rows.py` | every band of rows equals the whole picture decoded at once, with and without restart markers; the Huffman lookup table changes no pixel |
| `haller/vendor.sh` | makes the copy and records the git tree id of the copied directory |
| `haller/weights.py` | downloads, checks and converts the weights (below) |
| `haller/pio_weights.py` | PlatformIO pre-build script of the envs `haller_selftest`, `sim_haller` and `rp2350_haller`: makes the weights at build time |
| `haller/selftest/` | self test of the networks, shared by the computer, QEMU and board builds; `expected.txt` holds its hashes |
| `src/haller_selftest/`, env `haller_selftest` | the self test as a board program |
| `haller/tests/` | tests run on a computer |
| `haller/comparison/` | a script that runs Goldfish's word reader and Haller-2 lite on the same pictures ([README](comparison/README.md)) |

**Why a copy and not a submodule or a subtree**: Goldfish builds with PlatformIO from its own tree, and the engine
lives in a subdirectory of a much larger repository (a fork of SeedSigner). A plain copy keeps the firmware build
self-contained. `haller/vendor.sh` records the git tree id of the copied directory. A tree id depends only on the
files, so `git rev-parse <commit>:src/seedsigner/helpers/haller/native` in seedsigner-haller gives the same id for
the commit the copy comes from, and `haller/tests/test_vendored.py` fails if a vendored file is edited here. Changes
to the engine are made in seedsigner-haller and copied again, never edited in place.

## Weights

No weights are committed. `haller/weights.py` downloads `haller-2.bin` and `SHA256SUMS` from the
[haller-2 release](https://github.com/haller-project/haller/releases/tag/haller-2), checks `SHA256SUMS` against a
hash written in the script and the weights against `SHA256SUMS`, then converts them with the vendored
`lib/haller/native/int8/hw8_ref.py`: 8-bit packing (`w8 = clip(round_half_even(w16 / 16), ±127)`), then the 16-bit
pairs read by the board's kernels. Both results are checked against hashes written in the script. Output:
`.pio/haller/`.

## Build and test

All commands run from `firmware/`.

On a computer (C compiler, `make`, `git`, Python 3 with numpy and pytest; the tests download the weights
themselves):

```bash
python -m pytest haller/tests                   # weights checks, self test, vendored copy unchanged
```

On an emulated Cortex-M33 (Arm GNU Toolchain `arm-none-eabi-gcc` with newlib-nano and rdimon, `make`,
`qemu-system-arm`):

```bash
python haller/weights.py                        # weights into .pio/haller
haller/selftest/run_qemu.sh                     # builds, runs under QEMU, compares with expected.txt
```

Goldfish with Haller reading the page:

```bash
pio run -e sim_haller && .pio/build/sim_haller/program     # the simulator (needs libx11-dev)
uv run --with-requirements e2e/requirements.txt pytest e2e/test_haller_reading.py
# one more "Verified" test and its screenshot use a synthetic page of the Haller regression cases (seedsigner-haller):
HALLER_REGRESSION_DIR=.../tests/handwriting_regression uv run --with-requirements e2e/requirements.txt pytest e2e/test_haller_reading.py
SIM_SHOTS=DIR .pio/build/sim_haller/program              # screenshots of the reading (PPM) into DIR
pio run -e rp2350_haller                                    # the board firmware: builds, not usable yet (above)
```

On the board:

```bash
pio run -e haller_selftest                      # makes the weights, builds the test program
```

This replaces the signer on the board until you flash the signer again. Hold BOOT while plugging the board in, copy
`.pio/build/haller_selftest/firmware.uf2` to the drive that appears, and open the USB serial port: the program runs
the networks on one core, then on both, and prints the hash lines of `haller/selftest/expected.txt` with the work
size and the time of each step. The same hashes as `expected.txt` mean that the board computes the same bits as
the computer. To go back to the signer, build it with `pio run` and copy `.pio/build/rp2350_touch_lcd_2/firmware.uf2`
the same way.

## Licenses

Goldfish is MIT licensed (`LICENSE`, Alby Inc.). The Haller engine in `lib/haller/native` is MIT licensed
(`lib/haller/LICENSE.md`, the license of the repository it is copied from); the correctly rounded math functions
in it come from CORE-MATH (MIT, notices in their files). The Haller-2 weights are published under the MIT license
with the haller-2 release. The self test and the scripts of this folder are MIT licensed, as the rest of Goldfish.
