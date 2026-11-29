"""Score the firmware's page reader + word reader end to end on labelled photos.

labels.json (next to the images):
  [{"file": "img01.png", "words": [{"text": "dutch", "box": [x0, y0, x1, y1]}, ...]}, ...]
text is the word as written (4 letters for a short form), box the word's
pixels in the image.

Each labelled word is matched to the found word whose box covers most of it.
  right   matched, the right word, offered
  WRONG   matched, a wrong word, offered
  none    matched, not offered (the user types it)
  missed  no found word covers it
Found words that match no label but were offered anyway are counted as
"stray" (a number, a heading, a margin line read as a word).

An entry may also give "seed", the page's words in order. The words offered
are then scored against that list too, without boxes or order:
  in list      offered, one of the page's words (each counts once)
  not in list  offered, not one of them (a misread, or a title read as a word)
  whole page   every word of the list offered, nothing else offered
  in place     offered in the right slot: the device's Check words list is the
               words in reading order, guessed rows included, so slot i is
               the i-th word found; a word of the list in another slot is
               "wrong slot" (column or row order mixed up)
  count off    pages where the number of slots differs from the list's

Pages go through the board's path (board_cli): the camera frames the
labelled words with --margin of their extent on each side (4:3, the board's
view; the whole photo if some listed words have no box), the words are found on its 240x180 still and cut from its 480x360
picture in bands, as on the device held close to the page. With --side N
(page_cli), each photo is instead shrunk by a whole factor to at most N
pixels and the words are found and cut on that one picture: what a sharper
camera would read, not the board.

Usage (from firmware/, after handwriting/build.sh):
  python3 handwriting/eval_pages.py <dir> [<dir> ...] [--margin 0.1 | --side N] [--jobs 8] [--show]
"""
import argparse
import json
import os
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
CLI, BOARD_CLI = os.path.join(OUT, "page_cli"), os.path.join(OUT, "board_cli")


def framing(e, margin):
    """The board's view of a page held close: the labelled words' extent plus
    margin of it on each side, grown to 4:3 about its centre. The whole photo
    (board_cli takes an empty window as that) when some of the page's listed
    words have no box: a window around the others could leave them out."""
    bs = [w["box"] for w in e.get("words", [])]
    if not bs or len(bs) < len(e.get("seed", [])):
        return [0, 0, 0, 0]
    x0, y0 = min(b[0] for b in bs), min(b[1] for b in bs)
    x1, y1 = max(b[2] for b in bs), max(b[3] for b in bs)
    w, h = (x1 - x0) * (1 + 2 * margin), (y1 - y0) * (1 + 2 * margin)
    w, h = max(w, h * 4 / 3), max(h, w * 3 / 4)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [round(cx - w / 2), round(cy - h / 2), round(cx + w / 2), round(cy + h / 2)]


def bbox(corners):
    xs, ys = corners[0::2], corners[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def covered(label, found):
    """Fraction of the label box inside the found box."""
    x0, y0, x1, y1 = label
    a0, b0, a1, b1 = found
    iw, ih = max(0, min(x1, a1) - max(x0, a0)), max(0, min(y1, b1) - max(y0, b0))
    return iw * ih / max(1, (x1 - x0) * (y1 - y0))


def right_word(text, word):
    return word == text or (len(text) == 4 and word.startswith(text))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--margin", type=float, default=0.1, help="room around the words, per side, of their extent")
    ap.add_argument("--side", type=int, help="not the board's path: the whole photo shrunk to this longer side (page_cli)")
    ap.add_argument("--jobs", type=int, default=max(1, os.cpu_count() // 3))
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()
    total, per_dir = Counter(), {}
    for d in args.dirs:
        labels = json.load(open(os.path.join(d, "labels.json")))
        files = [os.path.join(d, e["file"]) for e in labels]
        if args.side:
            jobs = files
            run = lambda c: subprocess.run([CLI, str(args.side)] + c, capture_output=True, text=True, check=True).stdout
        else:
            jobs = [[f] + [str(v) for v in framing(e, args.margin)] for e, f in zip(labels, files)]
            run = lambda c: subprocess.run([BOARD_CLI] + sum(c, []), capture_output=True, text=True, check=True).stdout
        chunks = [jobs[i::args.jobs] for i in range(args.jobs) if jobs[i::args.jobs]]
        with ThreadPoolExecutor(len(chunks)) as pool:
            out = "".join(pool.map(run, chunks))
        results = {json.loads(l)["file"]: json.loads(l) for l in out.splitlines()}
        t = Counter()
        for e, f in zip(labels, files):
            # rows the reader only guessed: the device lists and reads them only
            # when words are missing. board_cli already applies that count, so
            # its guessed rows are scored like any other; page_cli has no count
            found = [w for w in results[f].get("words", []) if args.side is None or not w.get("guessed")]
            boxes = [bbox(w["corners"]) for w in found]
            used = set()
            img_t = Counter()
            if "seed" in e:
                left = Counter(e["seed"])
                for w in found:
                    if w["ok"]:
                        hit = next((s for s in left if left[s] and right_word(s, w["word"])), None)
                        if hit:
                            left[hit] -= 1
                        img_t["in list" if hit else "not in list"] += 1
                img_t["list"] = len(e["seed"])
                img_t["pages"] = 1
                img_t["whole page"] = img_t["in list"] == len(e["seed"]) and not img_t["not in list"]
                slots = results[f].get("words", [])
                for i, w in enumerate(slots):
                    if not w["ok"]:
                        continue
                    if i < len(e["seed"]) and right_word(e["seed"][i], w["word"]):
                        img_t["in place"] += 1
                    elif any(right_word(t, w["word"]) for t in e["seed"]):
                        img_t["wrong slot"] += 1
                img_t["count off"] += len(slots) != len(e["seed"])
            for lw in e.get("words", []):
                cov = [covered(lw["box"], b) for b in boxes]
                k = max(range(len(cov)), key=cov.__getitem__) if cov else -1
                if k < 0 or cov[k] < 0.5:
                    v = "missed"
                else:
                    used.add(k)
                    w = found[k]
                    v = ("right" if right_word(lw["text"], w["word"]) else "WRONG") if w["ok"] else "none"
                    if args.show and v != "right":
                        print(f"  {e['file']:12} {lw['text']:9} {v:6} read={w['word']:9} margin={w['margin']:.1f}")
                if args.show and v == "missed":
                    print(f"  {e['file']:12} {lw['text']:9} missed")
                img_t[v] += 1
            img_t["stray"] = sum(1 for k, w in enumerate(found) if k not in used and w["ok"])
            img_t["found"] = len(found)
            if args.show:
                print(f"{e['file']:12} {len(e['words']):3} words: " + ", ".join(f"{k} {img_t[k]}" for k in
                      ("right", "WRONG", "none", "missed", "stray")) + f" (found {len(found)})")
            t += img_t
        per_dir[d] = t
        total += t
    for d, t in list(per_dir.items()) + [("total", total)]:
        n = t["right"] + t["WRONG"] + t["none"] + t["missed"]
        print(f"{os.path.basename(d.rstrip('/')):10} {n:4} words: right {t['right']} ({100 * t['right'] / max(1, n):.0f}%), "
              f"WRONG {t['WRONG']}, none {t['none']}, missed {t['missed']}, stray offered {t['stray']}")
        if t["pages"]:
            print(f"{'':10} {t['list']:4} listed: in list {t['in list']} ({100 * t['in list'] / t['list']:.0f}%), "
                  f"not in list {t['not in list']}, whole page {t['whole page']} of {t['pages']}")
            print(f"{'':10} {'':4}         in place {t['in place']} ({100 * t['in place'] / t['list']:.0f}%), "
                  f"wrong slot {t['wrong slot']}, slot count off on {t['count off']} of {t['pages']} pages")


if __name__ == "__main__":
    main()
