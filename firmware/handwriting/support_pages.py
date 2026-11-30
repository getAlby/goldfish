"""Board-like test pages for the page reader: a random BIP-39 test seed
written onto Haller's photos of blank writing supports (haller-blank-supports,
https://github.com/haller-project/haller release haller-1, MIT): real paper,
real light, real perspective, a hand or a sleeve over a corner, taken with a
phone and with SeedSigner's Raspberry Pi camera.

Each page: a valid 12- or 24-word test seed (never used for funds), in one or
two columns, with or without row numbers, capitals, lowercase or mixed, drawn
with the training strips' glyphs (EMNIST letters and the handwriting fonts,
strips.ink_layer) on the support's printed lines (or a random pitch on plain
paper), inside the sheet's quadrilateral and through its perspective, under
the occluder mask, away from the support's own marks ("exclure"). Ink is one
of:
  pen     black or blue, dark
  pencil  grey, thinner, grainy
  faint   a pale pen or a light pencil
then blurred like the photo. Photos are shrunk to at most --side pixels (the
board frames the words and shrinks them to its 240x180 still anyway) and
turned so the sheet is upright with at most 8 degrees of tilt, as the board is
held over a page (many of the photos show the sheet sideways or askew;
page_find takes +-15 degrees). Too few lines for 24 words: 12. Writing too
wide for its column: smaller. On the board's still (eval_pages.py's framing)
a word is a median 9 pixels high on a 24-word page, 12 on a 12-word page
(gptimage2 val: 8 and 9).

Output (--out): the pages as PNG and labels.json in eval_pages.py's format
("file", "seed", "words" with "text" and "box"; plus "support", "device",
"ink", "layout"), and the same entries split by group in subfolders, so
eval_pages.py prints one line each:
  ink-pen/ ink-pencil/ ink-faint/   phone/ seedsigner/   words-12/ words-24/
  support-<type>/ (Haller's support names: ligne, grands_carreaux, quadrille, postit, ...)
A word more than 8% hidden by the mask gets no box (the page is then framed
whole by eval_pages.py); layouts are retried to avoid that.

Run from firmware/handwriting, after unpacking the tar into data/:
  uv run --with numpy --with pillow python support_pages.py \\
      --supports data/haller-blank-supports --emnist data/emnist_byclass_train.npz \\
      --fonts data/fonts --out data/supports-pages
"""
import argparse
import glob
import hashlib
import json
import os
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageFilter

from strips import Glyphs, bip39_words, ink_layer

WORDS = bip39_words()
G = None   # Glyphs, one per worker


def test_seed(rng, n):
    """A valid mnemonic of n words: n-1 random words, the last from the
    remaining entropy bits and the checksum (as make_page.py)."""
    cs = n // 3
    idx = [int(i) for i in rng.choice(2048, n - 1, replace=False)]
    bits = "".join(f"{i:011b}" for i in idx) + "".join(str(int(b)) for b in rng.integers(0, 2, 11 - cs))
    entropy = int(bits, 2).to_bytes(n * 4 // 3, "big")
    idx.append(int(bits[-(11 - cs):] + f"{hashlib.sha256(entropy).digest()[0] >> (8 - cs):0{cs}b}", 2))
    return [WORDS[i] for i in idx]


def homography(src, dst):
    """3x3 H with dst ~ H @ src for four point pairs."""
    a = []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    h = np.linalg.svd(np.array(a, np.float64))[2][-1]
    return (h / h[-1]).reshape(3, 3)


def apply(H, pts):
    p = np.c_[np.asarray(pts, np.float64), np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:]


def inside(poly, x, y):
    """Point in a convex quadrilateral (either winding)."""
    s = []
    for (x0, y0), (x1, y1) in zip(poly, np.roll(poly, -1, 0)):
        s.append((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0))
    return all(v >= 0 for v in s) or all(v <= 0 for v in s)


def init(emnist, fonts):
    global G
    d = np.load(emnist)
    G = Glyphs(d["x"], d["y"], sorted(glob.glob(os.path.join(fonts, "*.ttf"))))


def write_word(text, h, rng, case):
    shown = text.upper() if case == "caps" else text.lower() if case == "lower" else text[0].upper() + text[1:]
    return ink_layer(shown, G, rng, h)


def layout(ann, Wr, Hr, n, rng):
    """Rows (baselines, as fractions of the rectified height), columns and
    letter height for n words, or None if they don't fit."""
    lg = ann.get("lignes", {})
    if lg.get("libre"):
        pitch = rng.uniform(lg["pas_min"], lg["pas_max"])
        first = rng.uniform(0.05, 0.2)
        avail = int((0.95 - first) / pitch) + 1
        lines = [first + k * pitch for k in range(avail)]
    else:
        pitch = lg["pas"]
        lines = [lg["y0"] + k * pitch for k in range(1, lg["n"] + 1)]
        lines = [y for y in lines if 0.03 < y < 0.98]
    if pitch * Hr < 12:
        return None
    marge = lg.get("marge", 0.08)
    for cols in ([1, 2] if rng.random() < 0.5 else [2, 1]):
        rows = n // cols
        step = 1 if len(lines) < 2 * rows or rng.random() < 0.7 else 2   # sometimes every other line
        if len(lines) < (rows - 1) * step + 1:
            continue
        start = int(rng.integers(0, len(lines) - (rows - 1) * step))
        return {"rows": [lines[start + k * step] for k in range(rows)], "cols": cols, "pitch": pitch,
                "marge": marge}
    return None


def make_page(job):
    ann_path, out_dir, k, seed, side = job
    rng = np.random.default_rng(seed)
    root = os.path.dirname(os.path.dirname(ann_path))
    ann = json.load(open(ann_path))
    img = Image.open(os.path.join(root, ann["image"])).convert("RGB")
    mask = None
    if ann.get("masque") and os.path.exists(os.path.join(root, ann["masque"])):
        mask = Image.open(os.path.join(root, ann["masque"])).convert("L").resize(img.size)
    quad = np.array(ann["page"], np.float64)
    excl = [np.array(q, np.float64) for q in ann.get("exclure", [])]
    f = min(1.0, side / max(img.size))
    img = img.resize((round(img.width * f), round(img.height * f)), Image.LANCZOS)
    mask = mask.resize(img.size) if mask is not None else None
    quad, excl = quad * f, [q * f for q in excl]
    # the writing upright and nearly level, as the board is held over a page
    # (page_find takes up to +-15 degrees): the photo turned until the sheet's
    # top edge runs right, then a random tilt of up to 8 degrees left in
    dx, dy = quad[1] - quad[0]
    turn = np.degrees(np.arctan2(dy, dx)) + rng.uniform(-8, 8)
    w0, h0 = img.size
    img = img.rotate(turn, Image.BICUBIC, expand=True, fillcolor=(60, 60, 60))
    mask = mask.rotate(turn, Image.BILINEAR, expand=True, fillcolor=0) if mask is not None else None
    t, (W, H) = np.radians(turn), img.size
    rot = lambda q: np.c_[W / 2 + (q[:, 0] - w0 / 2) * np.cos(t) + (q[:, 1] - h0 / 2) * np.sin(t),
                          H / 2 - (q[:, 0] - w0 / 2) * np.sin(t) + (q[:, 1] - h0 / 2) * np.cos(t)]
    quad, excl = rot(quad), [rot(q) for q in excl]
    if mask is not None:
        mask = np.asarray(mask, np.float32) / 255
    Wr = (np.hypot(*(quad[1] - quad[0])) + np.hypot(*(quad[2] - quad[3]))) / 2
    Hr = (np.hypot(*(quad[3] - quad[0])) + np.hypot(*(quad[2] - quad[1]))) / 2
    Wr, Hr = int(Wr), int(Hr)
    rect = [(0, 0), (Wr, 0), (Wr, Hr), (0, Hr)]
    Hm = homography(rect, quad)          # rectified page -> image
    Hinv = np.linalg.inv(Hm)
    excl = [apply(Hinv, q) for q in excl]

    n = 12 if rng.random() < 0.6 else 24
    numbered = rng.random() < 0.6
    case = ["caps", "caps", "lower", "mixed"][rng.integers(4)]
    ink_kind = ["pen", "pen", "pencil", "faint"][rng.integers(4)]
    if layout(ann, Wr, Hr, n, np.random.default_rng(0)) is None:
        n = 12                           # too few lines for 24 rows (or 12 in two columns)
    words = test_seed(rng, n)
    best, scale = None, 1.0
    for attempt in range(40):
        lay = layout(ann, Wr, Hr, n, rng)
        if lay is None:
            break
        # big squares or wide rulings: smaller writing until the words fit their column
        h = int(lay["pitch"] * Hr * rng.uniform(0.5, 0.75) * scale)
        if h < 8:
            break
        ink = np.zeros((Hr, Wr), np.float32)
        x_left = (lay["marge"] + rng.uniform(0.01, 0.06)) * Wr
        col_w = (Wr * 0.95 - x_left) / lay["cols"]
        rows = len(lay["rows"])
        placed, fits = [], True
        for i, word in enumerate(words):
            col, row = divmod(i, rows)
            base_y = lay["rows"][row] * Hr - h * rng.uniform(0.0, 0.15)
            x = x_left + col * col_w + rng.normal(0, h * 0.1)
            pieces = []
            if numbered:
                pieces.append((f"{i + 1}" + ["", ".", ")", "."][rng.integers(4)], False))
            pieces.append((word, True))
            box = None
            for text, is_word in pieces:
                a, b = (write_word(text, h, rng, case) if is_word else ink_layer(text, G, rng, int(h * 0.9)))
                if a is None:
                    continue
                ah, aw = a.shape
                top, left = int(base_y - b), int(x)
                if top < 0 or left < 0 or top + ah > Hr or left + aw > min(Wr, x_left + (col + 1) * col_w):
                    fits = False
                    break
                region = ink[top:top + ah, left:left + aw]
                np.maximum(region, a, out=region)
                if is_word:
                    ys, xs = np.nonzero(a > 0.3)
                    box = (left + xs.min(), top + ys.min(), left + xs.max() + 1, top + ys.max() + 1)
                x = left + aw + h * rng.uniform(0.3, 0.9)
            if not fits or box is None:
                fits = False
                break
            placed.append(box)
        if not fits:
            scale = max(0.35, scale * 0.85)
            continue
        # on the support's own marks: try again
        if any(inside(q, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for q in excl for b in placed):
            continue
        img_boxes, hidden = [], 0
        for b in placed:
            c = apply(Hm, [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
            x0, y0 = c.min(0)
            x1, y1 = c.max(0)
            if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                img_boxes.append(None)
                hidden += 1
                continue
            bx = [int(x0), int(y0), int(np.ceil(x1)), int(np.ceil(y1))]
            if mask is not None and mask[bx[1]:bx[3], bx[0]:bx[2]].mean() > 0.08:
                img_boxes.append(None)
                hidden += 1
                continue
            img_boxes.append(bx)
        if best is None or hidden < best[0]:
            best = (hidden, ink, img_boxes, h)
        if hidden == 0:
            break
    if best is None:
        return None
    hidden, ink, img_boxes, h = best

    # ink look, in the rectified page
    if ink_kind == "pencil" or (ink_kind == "faint" and rng.random() < 0.5):
        ink_im = Image.fromarray((ink * 255).astype(np.uint8))
        if h > 24:
            ink_im = ink_im.filter(ImageFilter.MinFilter(3))       # thinner stroke
        ink = np.asarray(ink_im, np.float32) / 255
        grain = np.asarray(Image.fromarray((rng.random(ink.shape) * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(0.7)), np.float32) / 255
        ink *= np.clip(0.8 + 1.2 * (grain - 0.5), 0.3, 1)
        colour = np.array([0.42, 0.42, 0.44]) if ink_kind == "pencil" else np.array([0.55, 0.55, 0.57])
        strength = rng.uniform(0.75, 1.0) if ink_kind == "pencil" else rng.uniform(0.6, 0.8)
    else:
        colour = np.array([0.12, 0.12, 0.14]) if rng.random() < 0.55 else np.array([0.15, 0.22, 0.55])
        strength = rng.uniform(0.85, 1.0) if ink_kind == "pen" else rng.uniform(0.5, 0.7)
        if ink_kind == "faint":
            colour = colour * 0.5 + 0.5 * rng.uniform(0.55, 0.7)
    ink *= strength
    # onto the photo: rectified -> image (PIL wants image -> rectified coefficients)
    c = Hinv.flatten() / Hinv[2, 2]
    alpha = Image.fromarray((np.clip(ink, 0, 1) * 255).astype(np.uint8)).transform(
        (W, H), Image.PERSPECTIVE, tuple(c[:8]), Image.BILINEAR)
    blur = rng.uniform(0.9, 1.6) if ann.get("appareil") == "pi" else rng.uniform(0.4, 1.0)
    alpha = np.asarray(alpha.filter(ImageFilter.GaussianBlur(blur)), np.float32) / 255
    if mask is not None:
        alpha *= 1 - mask
    px = np.asarray(img, np.float32)
    px = px * (1 - alpha[..., None] * (1 - colour[None, None, :]))
    px += rng.normal(0, 1.5, px.shape) * alpha[..., None]
    name = f"{os.path.splitext(os.path.basename(ann['image']))[0]}_{k}.png"
    Image.fromarray(np.clip(px, 0, 255).astype(np.uint8)).save(os.path.join(out_dir, name))
    return {"file": name, "seed": words,
            "words": [{"text": w, "box": b} for w, b in zip(words, img_boxes) if b is not None],
            "support": ann.get("support", "?"), "device": "seedsigner" if ann.get("appareil") == "pi" else "phone",
            "ink": ink_kind, "layout": f"{n} words, {'numbered' if numbered else 'plain'}, {case}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--supports", required=True, help="unpacked haller-blank-supports/")
    ap.add_argument("--emnist", required=True)
    ap.add_argument("--fonts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-support", type=int, default=2)
    ap.add_argument("--side", type=int, default=2000, help="longer side of the pages written")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=max(1, min(6, os.cpu_count() // 3)))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    anns = sorted(glob.glob(os.path.join(args.supports, "annotations", "*.json")))
    jobs = [(a, args.out, k, args.seed * 100000 + i * 10 + k, args.side)
            for i, a in enumerate(anns) for k in range(args.per_support)]
    with Pool(args.jobs, init, (args.emnist, args.fonts)) as pool:
        entries = [e for e in pool.map(make_page, jobs, chunksize=1) if e]
    json.dump(entries, open(os.path.join(args.out, "labels.json"), "w"), indent=0)
    groups = {}
    for e in entries:
        for g in (f"ink-{e['ink']}", e["device"], f"words-{len(e['seed'])}", f"support-{e['support']}"):
            groups.setdefault(g, []).append(dict(e, file="../" + e["file"]))
    for g, es in groups.items():
        os.makedirs(os.path.join(args.out, g), exist_ok=True)
        json.dump(es, open(os.path.join(args.out, g, "labels.json"), "w"), indent=0)
    print(f"{len(entries)} pages of {len(jobs)}, {sum(len(e['words']) for e in entries)} boxed words of "
          f"{sum(len(e['seed']) for e in entries)}; " + ", ".join(f"{g} {len(es)}" for g, es in sorted(groups.items())))


if __name__ == "__main__":
    main()
