"""A synthetic photo of a handwritten Shamir share (SLIP-39) for the e2e tests:
the share's words, numbered, in two columns, written in capitals in one
handwriting font (as one person writes) on plain paper, tilted, with uneven
light, on a dark table. No EMNIST needed: make_card.py's --hand drawing.

The tests use SLIP-39's own test vector 4 (2 of 3; a public test backup, never
real funds). Run from firmware/handwriting:
  uv run --with numpy --with pillow python make_share_page.py --font <dir>/Handlee-Regular.ttf \\
      --share "shadow pistol academic always ..." --seed 1 --out ../sim/samples/handwritten_share_a.png
"""
import argparse

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from make_card import hand_layer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", required=True, help="one handwriting .ttf")
    ap.add_argument("--share", required=True, help="the share's 20 words")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--angle", type=float, default=-2.0)
    args = ap.parse_args()
    words = args.share.split()
    if len(words) != 20:
        raise SystemExit("--share: need 20 words")
    rng = np.random.default_rng(args.seed)

    W, H, pad, table = 1000, 1150, 120, 60
    ink = np.zeros((H, W), np.float32)

    def write(text, x, base, h):
        a, b = hand_layer(text, args.font, rng, h)
        ah, aw = a.shape
        t = base - b
        y0, x0 = max(t, 0), max(x, 0)
        region = ink[y0:t + ah, x0:x + aw]
        region[:] = np.maximum(region, a[y0 - t:y0 - t + region.shape[0], x0 - x:x0 - x + region.shape[1]])

    rowh, h = 100, 44
    for k, word in enumerate(words):
        col, row = divmod(k, 10)
        x = 70 + col * 470 + int(rng.integers(-6, 7))
        base = 110 + row * rowh + int(rng.integers(-5, 6))
        write("%d." % (k + 1), x, base, h)
        write(word.upper(), x + (95 if k >= 9 else 70), base, h)

    paper = (1 - ink * 0.85) * 0.95
    yy, xx = np.mgrid[0:H, 0:W]
    paper = paper * (0.98 - 0.10 * (xx / W) - 0.06 * (yy / H))   # uneven light
    out = Image.new("L", (W + 2 * pad, H + 2 * pad), table)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rectangle((0, 0, W - 1, H - 1), fill=255)
    out.paste(Image.fromarray((np.clip(paper, 0, 1) * 255).astype(np.uint8)), (pad, pad), mask)
    out = out.rotate(args.angle, Image.BILINEAR, fillcolor=table)
    out = out.filter(ImageFilter.GaussianBlur(0.8))
    a = np.asarray(out, np.float32) + rng.normal(0, 3, (out.size[1], out.size[0]))
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(args.out)


if __name__ == "__main__":
    main()
