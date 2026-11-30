# Handwriting: the whole-word reader's model and tools

The firmware reads a photo of a handwritten backup with `src/app/page_reader.cpp`
(finds the words) and `src/app/word_reader.cpp` (reads each one). The
network in `src/app/word_model.h` is generated here. None of this runs on the
device; it needs Python with PyTorch (a GPU helps, a CPU works).

## Files

| File | What it does |
|---|---|
| `strips.py` | Draws synthetic training strips: one word (optionally with a row number), from EMNIST handwritten letters or a handwriting font, capitals, lowercase or mixed, with ruled lines, neighbouring rows, tilt, blur, shadows, noise |
| `gen_strips.py` | Draws a set of strips once and saves it (`x.npy`, `y.npy`, `len.npy`), so training runs at GPU speed |
| `train_words.py` | Trains the strip reader (CTC); scores it on labelled photos; `--init` continues from a checkpoint |
| `export_words.py` | Folds batch norm, quantises to int8 weights / int16 activations, writes `src/app/word_model.h` and `test/fixtures/word_vectors.h`, and checks the integer model against the float one |
| `model/words.pt` | The checkpoint `word_model.h` was exported from: start fine-tuning here |
| `make_page.py` | The synthetic test page `sim/samples/handwritten_page.png` |
| `make_card.py` | The landing page's demo backup `sim/samples/handwritten_page_demo.png`: the project's word card (`cards/`), filled in |
| `make_share_page.py` | A handwritten Shamir share (SLIP-39, 20 words) on plain paper, in one handwriting font: `sim/samples/handwritten_share_*.png` |
| `board_cli.cpp`, `page_cli.cpp`, `build.sh` | The firmware's page + word reader, built natively: on the board's still and bands, or on one shrunk photo |
| `eval_pages.py` | Scores the firmware end to end (photo in, words out) on labelled photos |
| `evalset/labels.json` | 9 web photos of handwritten demo seeds (175 words), each showing one whole seed: source pages, image links, word boxes |
| `fetch_evalset.py`, `fetch_fonts.sh` | Download those photos and the fonts into `data/` |
| `page_strips.py` | Cuts training strips from labelled page photos (e.g. `data/gptimage2/train`), several crops per word |
| `device_strips.py` | The same, but cut by the firmware's own page reader (`out/page_cli`), matched to the labelled boxes |
| `make_sheets.py` | Printable test cards (`data/sheets/sheets.pdf` + `key.json`): test seeds in handwriting fonts, styles varied per card, and blank cards to fill in yourself |
| `capture.py` | Shoots those cards with the board's own camera (the `camdump` test firmware), one folder per light setup, and scores them with `eval_pages.py` |
| `fetch_gptimage2.py` | Downloads Haller's gptimage2-v2 set (1,444 AI-generated photos of handwritten test seeds, MIT) into `data/gptimage2/`: `train/` and `val/` (Haller's split, ~90/10), and by style `caps/`, `lower/`, `cursive/` |
| `support_pages.py` | Board-like test pages: a random test seed written onto Haller's photos of blank paper, cards and sticky notes (phone and SeedSigner camera), through the sheet's perspective and under the hand in the picture; `labels.json` for `eval_pages.py`, split by ink, camera, support and seed length |

`data/` is not in git: downloads, generated strips, checkpoints and private photos go there.

## Run it

All from `firmware/handwriting`. Training and strip drawing can use a lot of
memory; run them capped so a mistake can't freeze the machine:

```bash
CAP="systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 -- nice -n 10"
```

```bash
./fetch_fonts.sh
uv run --with-requirements requirements.txt python -c "import torchvision, numpy as np; ds = torchvision.datasets.EMNIST('data/emnist', split='byclass', train=True, download=True); np.savez_compressed('data/emnist_byclass_train.npz', x=ds.data.numpy().transpose(0, 2, 1), y=ds.targets.numpy())"
uv run --with pillow python fetch_evalset.py
```

The larger test set (3.4 GB download): each page's true word list, plus word
boxes that Haller's own detector and readers placed. Those boxes leave out the
words Haller couldn't read clearly, so word-level scores on them run high;
`eval_pages.py` also scores the words offered against each page's list, which
doesn't depend on the boxes.

```bash
uv run python fetch_gptimage2.py
```

```bash
$CAP uv run --with-requirements requirements.txt python gen_strips.py --emnist data/emnist_byclass_train.npz --fonts data/fonts --n 500000 --out data/strips
$CAP uv run --with-requirements requirements.txt python train_words.py --data data/strips --out data/wordmodel --steps 20000 --init model/words.pt --eval data/seedimgs
$CAP uv run --with-requirements requirements.txt python export_words.py --ckpt data/wordmodel/words.pt --data data/strips --eval data/seedimgs
```

Then from `firmware/`: `pio test -e test -f test_word_reader`, and the end-to-end score:

```bash
handwriting/build.sh && python3 handwriting/eval_pages.py handwriting/data/seedimgs
python3 handwriting/eval_pages.py handwriting/data/gptimage2/val
```

This runs the board's own steps (`board_cli`): the camera frames the labelled
words with `--margin` (default 0.1) of their extent on each side, as held
close to the page; the words are found on its 240x180 still and cut from its
480x360 picture in bands, as `page_band` does, without hand movement. The
bands are 102 rows, what the board's heap gives (`page_band_alloc` asks for
96 KB and halves it: the simulator, with the board's heap, has 91 KB free
then). Rows the page finder only guessed are scored when the device would list
them (words missing), since it reads them too.
`--side N` (`page_cli`) instead shrinks each photo by a whole factor to at
most N pixels and finds and cuts the words on that one picture: far more
pixels per word than the board has, so it shows what a sharper camera would
read, not the device.

Train only on `data/gptimage2/train`; `val` is the test set.

Copy a checkpoint you keep over `model/words.pt`, next to the `word_model.h` it produced.

## Testing on the board's camera

`camdump` (`src/camdump/main.cpp`, env `camdump`) is a separate test
firmware, not the signer: it links only `src/board`'s camera, display and
touch, no app code, and turns USB serial on so the PC gets the camera's real
pictures: the 240x180 still `page_find` sees and the 480x360 picture strips
are cut from, taken in bands from later frames like the signer does.

```bash
./fetch_fonts.sh
uv run --with pillow --with numpy python make_sheets.py --fonts data/fonts --out data/sheets   # print at 100%
```

Write the `F` cards' words from the sheet's last page by hand. Then, from `firmware/`:

```bash
pio run -e camdump      # copy .pio/build/camdump/firmware.uf2 onto the BOOT drive
uv run --with pyserial --with pillow python handwriting/capture.py --light desk-lamp
```

Hold each card under the camera as you would a backup, then press Enter (or
tap the board). Run it once per light setup (e.g. `daylight`, `desk-lamp`,
`dim`, `side-shadow`, `glare`). Each setup gets its own folder under
`data/board/still/` and `data/board/zoom/`, with the sensor's exposure and gain
per shot in `labels.json`, so `capture.py --score` prints one line per setup.
`capture.py --boot` reboots the board to its BOOT drive, to flash the signer back.

To collect what goes wrong, run `capture.py --issues` and shoot any card,
typing its id and a note first (`P12 columns run together`). Each shot goes
through the board's reader at once and is saved to `data/board/issues/<day>/`
with its boxes drawn as the board lists them (green right slot, orange right
word in the wrong slot, red a wrong word, grey unread, blue a guessed row),
plus `issues.jsonl`. After a reader change, `capture.py --redraw <that folder>`
reads the shots again, redraws them and writes a `labels.json`, so
`eval_pages.py <that folder>` scores them.

## Where it stands

`model/words.pt` was fine-tuned in two runs of 20k steps from the
synthetic-only model: 60% synthetic strips (run 2 adding the 402 Google
handwriting fonts Haller lists, and whole-word script drawing) and 40% strips
cut from the gptimage2 `train` pages (`page_strips.py`). Word level, int8, at
margin 5, on the earlier set of 18 real photos: 340 of 384, 0 wrong (was
314, 1 wrong); gptimage2 `val` 1,856 of 1,894, 0 wrong (was 1,483, 0 wrong). Haller-1's best reader gets 328
(2 wrong) and 1,748 (0 wrong) on the same boxes.

End to end on the board's path, the 9 real photos in `data/seedimgs`
(175 words) and `val`'s 1,894 boxed words:

| room around the words, per side | real photos | `val` boxed words |
|---|---|---|
| none | 100 (57%), 1 wrong | 1,229 (65%), 5 wrong |
| 0.1 (default) | 86 (49%), 0 wrong | 1,178 (62%), 2 wrong |
| 0.25 | 71 (41%), 0 wrong | 1,041 (55%), 2 wrong |

Pages where some listed words have no box (29 in `val`) are framed whole.
At 0.1, of `val`'s 2,232 listed words 1,292 are offered, and 26 offered words
aren't on the page (titles, fingerprints). On `val`, finding the words loses
more than reading them: 414 boxed words (22%) are never found, since the
240x180 still gives a word about 10 pixels of height. The real photos lose
13 words to finding and read 53% of the rest. The closer the page is held,
the more is read.

The strips wait in the still's memory (2x240x180 bytes) until all are read,
and on a 24-word page they often don't fit: the last ones are lost and left
to type. Without that limit the same runs read 116 real and 1,284 `val`.

The same photos shrunk to at most 1000 pixels (`--side 1000`, words found at about
twice the still's resolution) read 134 real (1 wrong) and 1,608
`val` (5 wrong). Haller-1 end to end on `val`, at its own resolution, fills
in 1,898 right and 55 wrong (1,319 it calls sure, 0 wrong); on the earlier
18 real photos 178 right and 122 wrong (24 sure).

A third run with 25% strips cut by the firmware's own page reader
(`device_strips.py`) read more words end to end at 1000 pixels, on the
earlier 18 photos (265 real, 1,565 `val`, against 257 of 384 and 1,533 then) but
kept the same 4 wrong and added a confidently wrong word on `val`, so it
wasn't kept.

Test only on the real photos and on `data/gptimage2/val`: the other gptimage2
pages are training data.

## Board-like test pages (blank supports)

The photos above are sharp and well lit; the board isn't. `support_pages.py`
writes test seeds onto real photos of blank writing supports from Haller-1
(`haller-blank-supports.tar`, MIT: 144 photos of lined, squared and plain
paper, notebooks, sticky notes and cards, 14 of them taken with SeedSigner's
camera, with each sheet's corners, its printed lines and a mask of the hand
over it). Each page gets a valid 12- or 24-word test seed (never a real one),
one or two columns, with or without row numbers, capitals, lowercase or mixed,
in pen, pencil or faint ink, drawn with the training strips' glyphs on the
sheet's lines and through its perspective, turned upright with up to 8 degrees
of tilt as the board is held. The photos stay in `data/`. From `firmware/handwriting`:

```bash
mkdir -p data/haller-blank && cd data/haller-blank
gh release download haller-1 --repo haller-project/haller -p haller-blank-supports.tar -p DATASETS.sha256
grep haller-blank-supports.tar DATASETS.sha256 | sha256sum -c
cd .. && tar xf haller-blank/haller-blank-supports.tar && (cd haller-blank-supports && sha256sum --quiet -c SHA256SUMS)
cd .. && uv run --with numpy --with pillow python support_pages.py --supports data/haller-blank-supports \
    --emnist data/emnist_byclass_train.npz --fonts data/fonts --out data/supports-pages
```

Then from `firmware/` (after `handwriting/build.sh`), the whole set and its groups:

```bash
D=handwriting/data/supports-pages
python3 handwriting/eval_pages.py $D $D/ink-* $D/phone $D/seedsigner $D/words-* $D/support-*
```

With `--seed 1` and 2 pages per photo: 269 pages (19 photos leave too little
room for a seed), 3,790 boxed words, a median 12 pixels high on the board's
still for 12 words and 9 for 24 (`val`: 9 and 8). On the board's path, against
`val` and the 9 real photos measured again on the same commit:

| | words | right | wrong | found, not read | never found |
|---|---|---|---|---|---|
| supports, all | 3,790 | 1,829 (48%) | 25 | 1,210 (32%) | 726 (19%) |
| pen | 1,968 | 59% | 12 | 32% | 9% |
| pencil | 875 | 37% | 6 | 31% | 31% |
| faint | 947 | 37% | 7 | 33% | 30% |
| phone | 3,454 | 47% | 25 | 32% | 20% |
| SeedSigner camera | 336 | 59% | 0 | 31% | 10% |
| 12 words | 2,662 | 55% | 19 | 29% | 15% |
| 24 words | 1,128 | 31% | 6 | 39% | 29% |
| `val` | 1,894 | 1,335 (70%) | 5 | 419 (22%) | 135 (7%) |
| `val`, 102-row bands and guessed rows scored | 1,894 | 1,337 (71%) | 8 | 419 (22%) | 130 (7%) |
| real photos | 175 | 88 (50%) | 1 | 79 (45%) | 7 (4%) |

The other rows were measured before the eval cut 102-row bands and scored
guessed rows (it cut 204-row bands, which the board's heap can't give, and
left guessed rows out). On `val` that showed 3 more wrong words the board
offers: one read on a guessed row, two from the smaller bands.
On the 16 photos of the older real set it reads 117 of 348 (was 119), 1 wrong
either way. The supports pages and the 9 real photos haven't been measured
again.

By support, right: sticky notes 69%, plain 67%, coloured 63%, notebooks 55%,
folded or crumpled 50%, small squares 41%, lined 38%, large squares (Seyès) 33%,
graph paper 1% (3 of 300). None of the 14 SeedSigner photos is graph paper.

Where words are lost (share of boxed words, supports / `val`):

- never found 19% / 7%: no box at all 12% / 6% (three quarters of them pencil
  and faint ink), a box over less than
  half the word 5% / 1%, no rows on the page 2% / 0%.
- found, not read 32% / 22%: a box more than 1.6 times the word's width 13% /
  6%, one box over two words 7% / 5%, a box about right 10% / 4%, the strip
  store full (24 words) 2% / 6%.

The wide boxes come mostly from `page_band_refine`: it widens a word to the ink
along its row in the 2x band and drops only window rows that are mostly ink,
so a ruled or grid line a few degrees off the word's tilt (any page seen at an
angle) runs it on to the next word or the edge of the picture. On graph paper
the grid also survives `page_find`'s line eraser, which erases only straight
runs of 24 to 40 pixels: the grid's lines come out dashed and bent. Two
changes measured on these pages (requiring a column of ink to hold a stroke of
a quarter of the row height in refine; tracing thin, dashed, slightly bent lines
in `page_find`) read 1,932 supports, 1,426 `val` and 100 real words (from 1,829,
1,335 and 88) with 26, 5 and 0 wrong (from 25, 5 and 1), but the wrong words
aren't the same ones: some boxes that `page_find` had joined across two words
become readable, as the wrong one. Graph paper stays near 4%: its strips are
covered in grid. Not in the firmware yet.

Like the generated `val` pages these are simulated: the ink is drawn, not
photographed. Tune on them, but check against the real photos and a board.

