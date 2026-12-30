"""Training strips from board shots (capture.py's data/board folders), cut by
the board's own path (out/board_cli): each slot's strip gets that slot's seed
word. A page is used only when it has as many slots as seed words and no word
offered in another word's slot, so a shifted column can't mislabel strips.
--cards picks the cards (file name prefixes) to use: keep some out to test on.
Same output as gen_strips.py.

Run from firmware/handwriting, after build.sh:
  python3 board_strips.py data/board/zoom/bright ... --cards F01,F02,F03,F04,F07 --out data/strips_board
"""
import argparse
import json
import os
import subprocess
import tempfile

import numpy as np

from strips import STRIP_H, STRIP_W, encode

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "board_cli")
MAX_LABEL = 14


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--cards", required=True, help="comma-separated file name prefixes, e.g. F01,F02")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    cards = tuple(args.cards.split(","))
    xs, words, pages = [], [], 0
    for d in args.dirs:
        for e in json.load(open(os.path.join(d, "labels.json"))):
            if "seed" not in e or not e["file"].startswith(cards):
                continue
            with tempfile.TemporaryDirectory() as dump:
                f = os.path.join(d, e["file"])
                r = json.loads(subprocess.run([CLI, f, "0", "0", "0", "0"], capture_output=True, text=True, check=True,
                                              env=dict(os.environ, PAGE_DUMP=dump)).stdout)
                ws, seed = r.get("words", []), e["seed"]
                if len(ws) != len(seed) or any(w["ok"] and w["word"] != s and w["word"] in seed
                                               for w, s in zip(ws, seed)):
                    continue
                pages += 1
                for w, s in zip(ws, seed):
                    path = os.path.join(dump, f"{e['file']}_{w['piece']:02d}.pgm")
                    if not os.path.exists(path):
                        continue
                    raw = open(path, "rb").read()
                    xs.append(np.frombuffer(raw[-STRIP_H * STRIP_W:], np.uint8).reshape(STRIP_H, STRIP_W))
                    words.append(s.upper())
    print(f"{pages} pages, {len(xs)} strips")
    os.makedirs(args.out, exist_ok=True)
    y = np.zeros((len(words), MAX_LABEL), np.uint8)
    ln = np.zeros(len(words), np.uint8)
    for i, w in enumerate(words):
        c = encode(w)
        y[i, :len(c)], ln[i] = c, len(c)
    np.save(os.path.join(args.out, "x.npy"), np.stack(xs))
    np.save(os.path.join(args.out, "y.npy"), y)
    np.save(os.path.join(args.out, "len.npy"), ln)


if __name__ == "__main__":
    main()
