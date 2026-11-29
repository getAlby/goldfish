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
| `board_cli.cpp`, `page_cli.cpp`, `build.sh` | The firmware's page + word reader, built natively: on the board's still and bands, or on one shrunk photo |
| `eval_pages.py` | Scores the firmware end to end (photo in, words out) on labelled photos |
| `evalset/labels.json` | 9 web photos of handwritten demo seeds (175 words), each showing one whole seed: source pages, image links, word boxes |
| `fetch_evalset.py`, `fetch_fonts.sh` | Download those photos and the fonts into `data/` |
| `page_strips.py` | Cuts training strips from labelled page photos (e.g. `data/gptimage2/train`), several crops per word |
| `device_strips.py` | The same, but cut by the firmware's own page reader (`out/page_cli`), matched to the labelled boxes |
| `fetch_gptimage2.py` | Downloads Haller's gptimage2-v2 set (1,444 AI-generated photos of handwritten test seeds, MIT) into `data/gptimage2/`: `train/` and `val/` (Haller's split, ~90/10), and by style `caps/`, `lower/`, `cursive/` |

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
480x360 picture in bands, as `page_band` does, without hand movement.
`--side N` (`page_cli`) instead shrinks each photo by a whole factor to at
most N pixels and finds and cuts the words on that one picture: far more
pixels per word than the board has, so it shows what a sharper camera would
read, not the device.

Train only on `data/gptimage2/train`; `val` is the test set.

Copy a checkpoint you keep over `model/words.pt`, next to the `word_model.h` it produced.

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
