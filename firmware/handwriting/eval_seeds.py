"""Whole-seed score: on how many photos does the firmware read the whole seed
with nothing to fix by hand? A page counts when the words it lists (found and
guessed rows, in reading order) are exactly the seed's: every one filled in
and right, none extra, none missing.

The seed is a labels.json entry's "seed", or else its labelled words in
order, when there are 12 or 24 of them and they make a valid seed (photos of
several seeds, part of one, or made-up words are left out).

Pages go through the board's steps, framed as in eval_pages.py (--margin);
--side N shrinks the whole photo instead (page_cli).

Usage (from firmware/, after handwriting/build.sh):
  uv run --with embit python handwriting/eval_seeds.py <dir> [<dir> ...] [--margin 0.1 | --side N] [--show]
"""
import argparse
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from embit import bip39
from embit.wordlists.bip39 import WORDLIST

from eval_pages import BOARD_CLI, CLI, framing


def full(w):
    """A 4-letter short form -> its word."""
    if w in WORDLIST:
        return w
    m = [x for x in WORDLIST if x.startswith(w)] if len(w) == 4 else []
    return m[0] if len(m) == 1 else w


def seed_of(e):
    words = e.get("seed") or [w["text"] for w in e.get("words", [])]
    words = [full(w) for w in words]
    if len(words) not in (12, 24):
        return None
    try:
        return words if bip39.mnemonic_is_valid(" ".join(words)) else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--margin", type=float, default=0.1, help="room around the words, per side, of their extent")
    ap.add_argument("--side", type=int, help="not the board's path: the whole photo shrunk to this longer side (page_cli)")
    ap.add_argument("--jobs", type=int, default=max(1, os.cpu_count() // 3))
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()
    for d in args.dirs:
        entries = [(e, s) for e in json.load(open(os.path.join(d, "labels.json"))) for s in [seed_of(e)] if s]
        pages = [(os.path.join(d, e["file"]), s) for e, s in entries]
        if args.side:
            jobs = [f for f, _ in pages]
            run = lambda c: subprocess.run(["nice", "-n", "19", CLI, str(args.side)] + c, capture_output=True,
                                           text=True, check=True).stdout
        else:
            jobs = [[f] + [str(v) for v in framing(e, args.margin)] for (e, _), (f, _) in zip(entries, pages)]
            run = lambda c: subprocess.run(["nice", "-n", "19", BOARD_CLI] + sum(c, []), capture_output=True,
                                           text=True, check=True).stdout
        chunks = [jobs[i::args.jobs] for i in range(args.jobs) if jobs[i::args.jobs]]
        with ThreadPoolExecutor(max(1, len(chunks))) as pool:
            out = "".join(pool.map(run, chunks))
        results = {json.loads(l)["file"]: json.loads(l) for l in out.splitlines()}
        whole = 0
        for f, seed in pages:
            words = results[f].get("words", [])
            read = [w["word"] if w["ok"] else "?" for w in words]
            ok = read == seed
            whole += ok
            if args.show:
                wrong = sum(1 for a, b in zip(read, seed) if a != b) + abs(len(read) - len(seed))
                print(f"  {os.path.basename(f):12} {'WHOLE' if ok else f'{wrong:2} to fix'}  read {len(read)} of {len(seed)}"
                      + ("" if ok else f"  {' '.join(read)}"))
        print(f"{os.path.basename(d.rstrip('/')):10} whole seed read {whole} of {len(pages)} pages")


if __name__ == "__main__":
    main()
