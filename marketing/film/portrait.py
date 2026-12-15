"""Twenty-six second vertical edit. All 3D shots are composed for the tall gate."""

import argparse
import random
from math import cos, pi, sin
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from finish import (
    BODY,
    DIM,
    INK,
    MIST,
    ORANGE,
    TANGERINE,
    TITLE,
    WHITE,
    background,
    bitmap,
    composite,
    encode,
    grain,
    label,
    logo,
    paste,
    square,
)
from timeline import (
    FPS,
    PORTRAIT_END,
    PORTRAIT_LENGTH,
    ease,
    mix,
    out,
    portrait_shot,
    ramp,
    source_time,
)


def type_line(
    im, txt, y, size, ink, t, start, end, *, face=TITLE, track=-0.035, rise=30, x=540, align="center"
):
    k = 1920 / 1080
    label(
        im,
        txt,
        x * k,
        y * k,
        round(size * k),
        ink,
        start,
        end,
        t,
        align,
        face,
        track,
        rise * k,
        0.249,
        0.133,
    )


def brand(im, name, x, y, w, strength=1):
    k = 1920 / 1080
    logo(im, name, x * k, y * k, w * k, strength)


def headings(im, i, t):
    def line(txt, y, size, color, start, end, **options):
        type_line(im, txt, y, size, color, t, start, end, **options)

    if i in (0, 1):
        brand(im, "lockup-dark", 540, 190, 590, 1 - ease(2.39, 2.65, t))
        line("Less to trust.", 365, 97, WHITE, -1, 2.65, rise=0)
        line(
            "A bitcoin signer with no stored keys.",
            445,
            46,
            MIST,
            -1,
            2.61,
            face=BODY,
            track=-0.027,
            rise=0,
        )
    elif i == 3:
        line("Board and camera.", 240, 80, INK, 4.01, 5.91)
        line("About $20.", 330, 83, TANGERINE, 4.14, 5.91)
        line("3D-printed case.", 302, 85, INK, 5.93, 7)
    elif i == 7:
        line("Scan your", 232, 78, INK, 7.12, 8.75)
        line("handwritten backup.", 322, 81, TANGERINE, 7.24, 8.75)
        line("Check each word.", 304, 86, INK, 9.34, 10.5)
    elif i == 8:
        line("No Wi-Fi. No Bluetooth.", 232, 70, WHITE, 10.51, 12.03)
        line("Scan the QR from your wallet.", 310, 47, MIST, 10.65, 12.03, face=BODY, track=-0.03)
    elif i == 9:
        line("Check the amount,", 269, 82, WHITE, 13, 15)
        line("fee and addresses.", 365, 82, ORANGE, 13.1, 15)
    elif i == 11:
        line("Goldfish signs.", 270, 88, INK, 17.2, 19)
        line("Your wallet sends.", 370, 86, TANGERINE, 17.34, 19)
    elif i == 12:
        line("Unplug.", 246, 92, WHITE, 20.36, 22.5)
        line("It forgets.", 349, 100, ORANGE, 20.56, 22.5)
        line("Your keys are never saved.", 437, 52, MIST, 20.83, 22.5, face=BODY, track=-0.03)
    return im


def stream(im, t, idx, *, clearance=0.238):
    if idx not in (8, 12):
        return
    s = im.width / 1080
    d = ImageDraw.Draw(im, "RGBA")
    if idx == 8:
        strength = ease(17.68, 17.96, t) * (1 - ease(18.75, 19.09, t))
        for i in range(50):
            r = random.Random(310 + i)
            p = ((t - 17.5) * r.uniform(0.61, 0.95) + r.random()) % 1
            x = (
                mix(0.446, 0.521 - 0.018 * ramp(17.5, 20, t), p)
                + sin(2 * pi * p) * 0.044
                + r.uniform(-0.135, 0.135) * (1 - p) ** 0.66
            )
            y = mix(0.41, 0.652 - 0.016 * ramp(17.5, 20, t), p)
            size = r.uniform(5, 21) * (0.27 + sin(p * pi) * 0.74)
            square(
                d,
                x * im.width,
                y * im.height,
                size * s,
                (255, 122 + r.randint(0, 43), 47, round(227 * sin(pi * p) * strength)),
            )
    else:
        for i in range(150):
            r = random.Random(i * 49)
            p = ramp(28.56 + r.random() * 0.15, 29.9 + r.random() * 0.76, t)
            if p == 0 or p >= 1:
                continue
            ph = r.random() * 2 * pi
            rad = r.uniform(0.09, 0.54) * (1 - (1 - p) ** 2)
            x = 0.5 + cos(ph) * rad
            y = 0.41 + sin(ph) * rad * 0.68 - 0.03 * p
            size = r.uniform(5, 23) * sin(pi * p) ** 0.57
            falloff = 1 - ease(29.20, 29.37, t) * (1 - ease(clearance, clearance + 0.054, y))
            square(
                d,
                x * im.width,
                y * im.height,
                size * s,
                (255, r.randint(106, 185), 51, round(187 * falloff * sin(pi * p) ** 2)),
            )
    del d


def closing(im, t, source):
    s = im.width / 1080
    w = 838
    y = 772
    n = round(t * FPS)
    fade = ease(23.26, 23.63, t)
    if fade < 1:
        tile = Image.open(Path("work") / (source + "-logo") / f"{n:04}.png").convert("RGBA")
        if tile.size != im.size:
            tile = tile.resize(im.size, Image.Resampling.LANCZOS)
        a = tile.getchannel("A")
        shadow = a.resize((270, 480)).filter(ImageFilter.GaussianBlur(6))
        shadow = shadow.point(lambda j: round(j * 0.24 * (1 - fade)))
        shade = Image.new("RGBA", im.size, (17, 31, 42))
        shade.putalpha(shadow.resize(im.size, Image.Resampling.BILINEAR))
        paste(im, shade, round(10 * s), round(32 * s))
        paste(im, tile, 0, 0)
        r = out(22.85, 23.47, t)
        if r > 0:
            orig = bitmap("lockup")
            name = orig.crop((round(105 * orig.width / 293.26), 0, orig.width, orig.height))
            glyph = name.resize(
                (round(name.width * s * w / 3000), round(name.height * s * w / 3000)),
                Image.Resampling.LANCZOS,
            )
            paste(im, glyph, (540 - w / 2 + 105 * w / 293.26 + 76 * (1 - r)) * s, (y - w * 0.1) * s, r)
    if fade > 0:
        brand(im, "lockup", 540, y, w, fade)
    type_line(im, "Less to trust.", 1001, 76, INK, t, 23.29, 27)
    type_line(im, "goldfish.getalby.com", 1114, 55, DIM, t, 23.53, 27, face=BODY, track=-0.03)
    type_line(im, "by", 1458, 39, DIM, t, 23.73, 27, x=487, align="right", face=BODY, track=-0.01, rise=0)
    brand(im, "alby", 581, 1446, 145, ease(23.73, 23.94, t))
    return im


def portrait(n, source="mobile", width=1080):
    t = n / FPS
    i = portrait_shot(t)
    st = source_time(t, i)
    h = width * 16 // 9
    # Plate-independent studio light. Pick a moving area of the same sweep.
    full = background(st, i, 640)
    cx = {0: 432, 1: 432, 8: 343, 9: 415, 10: 320, 12: 443}.get(i, 320)
    bg = cv.resize(full[:, cx - 150 : cx + 150], (width, h), interpolation=cv.INTER_CUBIC)
    if n < PORTRAIT_END:
        layer = Image.open(Path("work") / source / f"{n:04}.png").convert("RGBA")
        if layer.size != (width, h):
            layer = layer.resize((width, h), Image.Resampling.LANCZOS)
        im = composite(bg, layer, i, st, stream)
        if i in (0, 1):
            return np.asarray(headings(Image.fromarray(grain(im, n)), i, t))
        im = headings(im, i, t)
    else:
        im = closing(Image.fromarray(bg.clip(0, 255).astype("uint8")), t, source)
    return grain(im, n)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--folder", default="mobile")
    ap.add_argument("--frames", default="")
    ap.add_argument("--output", default="exports/Goldfish-Portrait.mp4")
    ap.add_argument("--audio", default="work/score-portrait.wav")
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--preset", default="slow")
    args = ap.parse_args()
    if args.frames:
        target = Path("work") / (args.folder + "-titles")
        target.mkdir(exist_ok=True)
        for f in map(int, args.frames.split(",")):
            Image.fromarray(portrait(f, args.folder, args.width)).save(target / f"{f:04}.png")
    else:
        encode(args, portrait, PORTRAIT_LENGTH, args.width * 16 // 9)
