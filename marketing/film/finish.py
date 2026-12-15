"""Linear timeline, studio backgrounds, Goldfish motion graphics, optical finishing and encode."""

import argparse
import math
import os
import random
import subprocess
import time
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from timeline import CUTS, FPS, LENGTH, ease, mix, out, ramp, shot

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
cv.setNumThreads(3)
INK = "#14222B"
PAPER = "#EDF2F4"
WHITE = "#FCFDFE"
ORANGE = "#FF7A2F"
TANGERINE = "#C2501A"
MIST = "#ABBDC7"
DIM = "#526570"
TITLE = "rethink-sans-latin-700"
MONO = "jetbrains-mono-latin-500"
BODY = "inter-latin-500"


# Bound bursts in the 1080p upload even during the spin and the moving QR.
# Leave headroom for audio and muxing under the 25 Mbps web upload limit.
HD_UPLOAD = [
    "-profile:v",
    "high",
    "-level:v",
    "4.1",
    "-refs",
    "4",
    "-bf",
    "2",
    "-maxrate:v",
    "18M",
    "-bufsize:v",
    "5400k",
]


@lru_cache(maxsize=64)
def font(size, family):
    return ImageFont.truetype(f"work/{family}.ttf", size)


@lru_cache(maxsize=90)
def lettering(text, size, color, family, tracking):
    # Draw once at twice HD resolution. Retain the font's kerning when tracking.
    face = font(2 * size, family)
    track = 2 * size * tracking
    run = Image.new("RGBA", (math.ceil(face.getlength(text) + abs(track) * len(text) + size), size * 4))
    draw = ImageDraw.Draw(run)
    for i, c in enumerate(text):
        x = face.getlength(text[: i + 1]) - face.getlength(c) + track * i
        draw.text((size * 0.2 + x, size * 2.35), c, anchor="ls", font=face, fill=color)
    box = run.getbbox()
    return run.crop(box), size * 2.35 - box[1]


@lru_cache(maxsize=8)
def bitmap(name):
    return Image.open(f"work/{name}.png").convert("RGBA")


def paste(dest, tile, x, y, opacity=1):
    if opacity <= 0.002:
        return
    alpha = tile.getchannel("A")
    if opacity < 0.998:
        alpha = alpha.point(lambda i: round(i * opacity))
    dest.paste(tile, (round(x), round(y)), alpha)


def label(
    dst,
    text,
    x,
    y,
    size,
    color,
    start,
    end,
    t,
    align="left",
    family=TITLE,
    track=-0.035,
    rise=44,
    attack=0.30,
    release=0.16,
):
    if t < start or t > end:
        return
    s = dst.width / 1920
    q = out(start, start + attack, t) if attack else 1
    r = ease(end - release, end, t) if release else 0
    pixels, base = lettering(text, size, color, family, track)
    realw, realh = [max(1, round(v * s / 2)) for v in pixels.size]
    xoff = {"left": 0, "center": 0.5, "right": 1}[align]
    op = ease(start, start + attack * 0.72, t) if attack else 1
    if op <= 0:
        return
    tile = pixels.resize((realw, realh), Image.Resampling.LANCZOS)
    paste(
        dst, tile, x * s - xoff * realw, (y + rise * (1 - q) - 0.50 * rise * r - base / 2) * s, op * (1 - r)
    )


def logo(dst, name, x, y, w, alpha=1):
    scale = dst.width / 1920
    im = bitmap(name)
    wh = (round(w * scale), round(w * scale * im.height / im.width))
    pic = im.resize(wh, Image.Resampling.LANCZOS)
    paste(dst, pic, x * scale - wh[0] / 2, y * scale - wh[1] / 2, alpha)


# Diffused horizon, falloff and a travelling key, in Goldfish ink and paper.
Y, X = np.mgrid[0:360, 0:640].astype("float32")
X /= 640
Y /= 360


def glow(cx, cy, rx, ry):
    return np.exp(-(((X - cx) / rx) ** 2) - ((Y - cy) / ry) ** 2)


def rgb(a):
    return np.array(a, "float32")


def background(t, idx, width):
    v = (t - CUTS[idx]) / (CUTS[idx + 1] - CUTS[idx])
    if idx in (0, 1):
        v = t / 4
        idx = 1
    if idx in (5, 6, 7):
        v = (t - 10.5) / 7
    if idx in [1, 2, 4, 8, 9, 10, 12]:
        key = {1: 0.754, 2: 0.37, 4: 0.76, 8: 0.55, 9: 0.68, 10: 0.5, 12: 0.765}[idx]
        field = glow(key - 0.07 + 0.135 * v, 0.44 + 0.06 * sin(pi * v), 0.34, 0.83)
        rear = glow(0.93, 0.78, 0.4, 0.49)
        wash = glow(0.39, 0.2, 0.9, 1.3)
        grad = rgb([4, 8, 12]) + field[..., None] * rgb([33, 46, 57]) + wash[..., None] * rgb([6, 10, 13])
        grad += rear[..., None] * rgb([12, 12, 12])
        if idx in [1, 4, 12]:
            warm = glow(0.81 - 0.1 * v, 0.65 + 0.16 * v, 0.252, 0.489)
            grad += warm[..., None] * rgb([31, 8, -2]) * 0.85
        if idx == 12:
            grad *= 1 - 0.42 * ease(28.68, 29.52, t)
        if idx == 4 and t < 8.75:
            r = ease(8.5, 8.75, t)
            grad = grad * r + (
                rgb([193, 209, 221]) + glow(0.55, 0.21, 0.76, 0.98)[..., None] * rgb([59, 44, 33])
            ) * (1 - r)
    else:
        if idx in (5, 6, 7):
            move = ease(12.32, 14.4, t)
            base = (231 - 30 * move, 218 - 12 * move, 200 + 5 * move)
            highlight = (24 + 27 * move, 32 + 11 * move, 41 - 6 * move)
        elif idx == 11:
            base = (176, 201, 218)
            highlight = (73, 50, 35)
        else:
            base = (193, 209, 221)
            highlight = (59, 44, 33)
        g = glow(0.41 + 0.14 * v, 0.21, 0.76, 0.98)
        grad = rgb(base) + g[..., None] * rgb(highlight)
        grad += glow(0.92 - 0.18 * v, 0.85, 0.37, 0.31)[..., None] * rgb([8, 6, 3])
        if idx >= 13:
            wrap = ease(33.42, 34.65, t)
            grad = (
                grad * (1 - wrap)
                + (rgb([237, 242, 244]) + glow(0.5, 0.4, 0.60, 0.8)[..., None] * rgb([11, 9, 8])) * wrap
            )
    return cv.resize(grad, (width, width * 9 // 16), interpolation=cv.INTER_CUBIC)


def square(d, x, y, w, color):
    if w < 1:
        return
    d.rounded_rectangle((x - w / 2, y - w / 2, x + w / 2, y + w / 2), radius=w * 0.21, fill=color)


def flow(dst, t, idx):
    # From the unsigned QR towards the reader. The modules sit behind both parts.
    if idx not in (8, 11, 12):
        return
    s = dst.width / 1920
    draw = ImageDraw.Draw(dst, "RGBA")
    if idx == 8:
        strength = ease(17.72, 17.98, t) * (1 - ease(18.75, 19.09, t))
        for i in range(52):
            r = random.Random(310 + i)
            p = ((t - 17.5) * r.uniform(0.74, 1.20) + r.random()) % 1
            x = mix(0.387, 0.631 - 0.032 * ramp(17.5, 20, t), p)
            y = (
                mix(0.62, 0.496 + 0.024 * ramp(17.5, 20, t), p)
                + sin(2 * pi * p) * 0.029
                + r.uniform(-0.119, 0.119) * (1 - p) ** 0.81
            )
            size = r.uniform(5, 22) * (0.28 + sin(p * pi) * 0.8)
            square(
                draw,
                x * dst.width,
                y * dst.height,
                size * s,
                (255, 122 + r.randint(0, 43), 47, round(227 * sin(pi * p) * strength)),
            )
    elif idx == 11:
        strength = ease(25.71, 26.28, t) * (1 - ease(27.58, 28, t))
        for i in range(25):
            r = random.Random(810 + i)
            p = ((t - 25.5) * 0.51 + r.random()) % 1
            x = 0.244 + p * 0.238
            y = 0.549 + sin(2 * pi * p) * 0.019 + r.uniform(-0.084, 0.084) * (0.7 + p)
            square(
                draw,
                x * dst.width,
                y * dst.height,
                s * r.uniform(4, 17),
                (14, 103, 158, int(145 * strength * sin(pi * p) ** 2)),
            )
    else:
        # A very short pulse of amber dies with the power, never travelling down the cable.
        for i in range(165):
            r = random.Random(i * 49)
            p = ramp(28.56 + r.random() * 0.15, 29.9 + r.random() * 0.76, t)
            if p == 0 or p >= 1:
                continue
            ph = r.random() * 2 * pi
            rad = r.uniform(0.09, 0.49) * (1 - (1 - p) ** 2)
            x = 0.65 + cos(ph) * rad
            y = 0.32 + sin(ph) * rad * 1.52 - 0.07 * p
            size = r.uniform(5, 25) * sin(pi * p) ** 0.57
            falloff = 1 - (1 - ease(0.46, 0.538, x)) * ease(0.23, 0.31, y)
            square(
                draw,
                x * dst.width,
                y * dst.height,
                size * s,
                (255, r.randint(106, 185), 51, round(187 * falloff * sin(pi * p) ** 2)),
            )
    del draw


def composite(bg, product, idx, t, portrait_flow=None):
    # Use small, defocused contact shadows on the light paper sets.
    width, height = product.size
    alpha = product.getchannel("A")
    if idx in [3, 5, 6, 7, 11, 13] or (idx == 4 and t < 8.75):
        mask_size = (180, 320) if portrait_flow else (320, 180)
        a = np.array(alpha.resize(mask_size, Image.Resampling.BILINEAR), np.float32) / 255
        # A softbox above left throws two soft overlapping penumbras.
        offset = 13 if idx != 13 else 9
        s1 = cv.GaussianBlur(
            cv.warpAffine(a, np.float32([[1, 0, 6], [0, 1, offset]]), mask_size), (0, 0), 10.5
        )
        s2 = cv.GaussianBlur(cv.warpAffine(a, np.float32([[1, 0, 14], [0, 1, 25]]), mask_size), (0, 0), 17)
        opacity = 0.10 * s1 + 0.154 * s2
        if idx == 4:
            opacity *= 1 - ease(8.5, 8.75, t)
        if idx == 13:
            opacity *= 1 - ease(33.57, 34.41, t)
        shade = cv.resize(opacity, (width, height), interpolation=cv.INTER_LINEAR)
        bg *= 1 - shade[..., None]
    bg = np.clip(bg, 0, 255).astype("uint8")
    im = Image.fromarray(bg)
    (portrait_flow or flow)(im, t, idx)
    # A gentle film curve, with neutral shadows on the lacquer and the LCD kept white.
    if idx in [0, 1, 2, 4, 8, 9, 10, 12]:
        curve = [max(0, min(255, round(((n / 255.0) ** 0.963) * 255))) for n in range(256)]
        product = product.convert("RGB").point(curve * 3)
    if idx == 3 and not portrait_flow:
        case_heading(im, t)
    im.paste(product, (0, 0), alpha)
    return im


def case_heading(im, t):
    tag(im, "3D-printed", 124, 494, t, 7.47, 8.51, INK, size=99)
    tag(im, "case.", 124, 599, t, 7.52, 8.51, INK, size=99)


def tag(dst, txt, x, y, t, start, end, ink=WHITE, align="left", size=110):
    label(dst, txt, x, y, size, ink, start, end, t, align)


def paired_line(im, t, words, accent, size, baseline, start, accent_in, end):
    a, b = [lettering(s, size, INK, TITLE, -0.035)[0].width / 2 for s in (words, accent)]
    x = (1920 - a - 31 - b) / 2
    tag(im, words, x, baseline, t, start, end, INK, size=size)
    tag(im, accent, x + a + 31, baseline, t, accent_in, end, TANGERINE, size=size)


def typography(im, idx, t):
    if idx in (0, 1):
        # Keep the entire cover locked to fixed coordinates through the opacity fade.
        logo(im, "lockup-dark", 515, 394, 751, 1 - ease(2.39, 2.68, t))
        label(im, "Less to trust.", 138, 623, 124, WHITE, -1, 2.66, t, rise=0, release=0.22)
        label(
            im,
            "A bitcoin signer with no stored keys.",
            143,
            732,
            46,
            MIST,
            -1,
            2.61,
            t,
            family=BODY,
            track=-0.029,
            rise=0,
            release=0.23,
        )
    elif idx == 3:
        # The price covers the board with its camera, without the case.
        paired_line(im, t, "Off-the-shelf board and camera.", "About $20.", 82, 971, 5.51, 5.65, 7.43)
    elif idx == 4:
        tag(im, "No Wi-Fi.", 144, 464, t, 8.62, 10.5, WHITE, size=124)
        tag(im, "No Bluetooth.", 144, 595, t, 8.76, 10.5, WHITE, size=124)
        label(
            im,
            "USB-C for power. QR codes for signing.",
            150,
            714,
            44,
            MIST,
            8.91,
            10.5,
            t,
            family=BODY,
            track=-0.029,
            rise=28,
        )
    elif idx == 5:
        tag(im, "Create new keys", 1390, 276, t, 10.51, 12.62, INK, "center", 102)
        tag(im, "with dice.", 1390, 397, t, 10.77, 12.62, TANGERINE, "center", 108)
    elif idx in (6, 7):
        tag(im, "Or scan your", 111, 165, t, 13.82, 16.49, INK, size=92)
        tag(im, "handwritten backup.", 111, 260, t, 13.99, 16.49, TANGERINE, size=91)
        tag(im, "Check each word.", 110, 210, t, 16.49, 17.5, INK, size=91)
    elif idx == 8:
        tag(im, "Scan the transaction QR.", 534, 192, t, 17.52, 19.47, WHITE, "center", 80)
    elif idx == 9:
        tag(im, "Check the", 134, 491, t, 19.91, 21.46, WHITE, size=107)
        tag(im, "amount and fee.", 134, 602, t, 20.05, 21.46, ORANGE, size=107)
        tag(im, "Verify every", 134, 491, t, 21.46, 23.5, WHITE, size=112)
        tag(im, "address.", 134, 607, t, 21.59, 23.5, ORANGE, size=112)
    elif idx == 11:
        tag(im, "Goldfish signs.", 947, 467, t, 25.79, 28, INK, size=104)
        tag(im, "Your wallet sends.", 947, 583, t, 26.11, 28, TANGERINE, size=104)
        label(
            im,
            "Scan the QR with your wallet.",
            949,
            689,
            49,
            DIM,
            26.27,
            28,
            t,
            family=BODY,
            track=-0.025,
            rise=26,
        )
    elif idx == 12:
        tag(im, "Unplug.", 137, 458, t, 29.14, 31.5, WHITE, size=138)
        tag(im, "It forgets.", 137, 598, t, 29.48, 31.5, ORANGE, size=138)
        label(
            im,
            "Your keys are never saved.",
            142,
            717,
            53,
            MIST,
            29.74,
            31.5,
            t,
            family=BODY,
            track=-0.033,
            rise=28,
        )
    elif idx == 13:
        tag(im, "Open source.", 960, 212, t, 31.54, 33.79, INK, "center", size=116)
    return im


# The 3D modules arrive on the exact grid of the official logo. Settle to its
# original flat artwork once the last piece has come to rest.
def signoff(dst, t, source):
    w = 1005
    scale = dst.width / 1920
    k = w / 293.26
    x0 = 960 - w / 2
    y0 = 421 - w * 0.1
    n = round(t * FPS)
    fade = ease(35.26, 35.63, t)
    if fade < 1:
        layer = Path("work") / (source + "-logo") / f"{n:04}.png"
        tile = Image.open(layer).convert("RGBA")
        if tile.size != dst.size:
            tile = tile.resize(dst.size, Image.Resampling.LANCZOS)
        a = tile.getchannel("A")
        # Shadows soften when the blocks are nearest the lens.
        shadow = a.resize((480, 270)).filter(ImageFilter.GaussianBlur(6))
        shadow = shadow.point(lambda j: round(j * 0.24 * (1 - fade)))
        shadow = shadow.resize(dst.size, Image.Resampling.BILINEAR)
        shade = Image.new("RGBA", dst.size, (17, 31, 42))
        shade.putalpha(shadow)
        paste(dst, shade, round(10 * scale), round(32 * scale))
        paste(dst, tile, 0, 0)
        r = out(34.85, 35.47, t)
        if r > 0:
            orig = bitmap("lockup")
            name = orig.crop((round(105 * orig.width / 293.26), 0, orig.width, orig.height))
            glyph = name.resize(
                (round(name.width * scale * w / 3000), round(name.height * scale * w / 3000)),
                Image.Resampling.LANCZOS,
            )
            paste(dst, glyph, (x0 + 105 * k + 76 * (1 - r)) * scale, y0 * scale, r)
    if fade > 0:
        logo(dst, "lockup", 960, 421, w, fade)
    label(dst, "Less to trust.", 960, 650, 80, INK, 35.26, 39, t, "center", TITLE, -0.04, 31, 0.46)
    label(dst, "goldfish.getalby.com", 960, 779, 54, DIM, 35.50, 39, t, "center", BODY, -0.031, 26, 0.36)
    amt = ease(35.76, 36.03, t)
    label(dst, "by", 915, 970, 35, DIM, 35.76, 39, t, "right", BODY, -0.01, 0, 0.29)
    logo(dst, "alby", 996, 959, 121, amt)
    return dst


def frame(n, source="proxy", width=1920):
    t = n / FPS
    idx = shot(t)
    bg = background(t, idx, width)
    if idx < 14:
        layers = Image.open(Path("work") / source / f"{n:04}.png").convert("RGBA")
        if layers.width != width:
            layers = layers.resize((width, width * 9 // 16), Image.Resampling.LANCZOS)
        img = composite(bg, layers, idx, t)
        if idx in (0, 1):
            # Put grain only behind the locked artwork, including during the fade.
            return np.asarray(typography(Image.fromarray(grain(img, n)), idx, t))
        img = typography(img, idx, t)
    else:
        img = Image.fromarray(bg.clip(0, 255).astype("uint8"))
    if t >= 34:
        img = signoff(img, t, source)
    return grain(img, n)


def grain(img, n):
    # Restrained one-level temporal grain to protect the broad gradients after encoding.
    raw = np.array(img)
    rng = np.random.default_rng(140 + n)
    noise = rng.integers(0, 4, (img.height, img.width), dtype=np.int16) - rng.integers(
        0, 4, (img.height, img.width), dtype=np.int16
    )
    noise = np.rint(noise * 0.58).astype(np.int16)
    for i in range(3):
        raw[:, :, i] = cv.add(raw[:, :, i], noise, dtype=cv.CV_8U)
    return raw


def encode(args, render_frame=frame, length=LENGTH, height=None):
    size = args.width
    height = height or size * 9 // 16
    track = Path(args.audio)
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    file = dest.with_name("." + dest.name)
    inputs = [
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{size}x{height}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
    ]
    if not track.is_file():
        raise FileNotFoundError(track)
    if track.resolve() == dest.resolve():
        raise ValueError("Choose a different output path from the source mix.")
    inputs += ["-i", str(track)]
    # An unchanged 38-second edit can reuse the finished MP4's AAC stream.
    # Always take picture from the newly rendered frames, even in a small proof.
    opts = ["-map", "0:v:0", "-map", "1:a:0"]
    if track.suffix.lower() == ".mp4":
        opts += ["-c:a", "copy"]
    else:
        opts += ["-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
    video = [
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:v",
        "libx264",
        "-x264-params",
        "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-preset",
        args.preset,
        "-crf",
        str(args.crf),
        "-g",
        "60",
        "-threads",
        "6",
    ]
    if (size, height) == (1920, 1080):
        video.extend(HD_UPLOAD)
    meta = [
        "-metadata",
        "title=" + getattr(args, "title", "Goldfish | Less to trust."),
        "-metadata",
        "artist=Alby",
        "-metadata",
        "comment=Music made with ElevenLabs Music v2.5. Sound design and edit for Goldfish.",
        "-movflags",
        "+faststart",
    ]
    cmd = ["ffmpeg", "-loglevel", "warning", "-y"] + inputs + video + opts + meta + [str(file)]
    pipe = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    then = time.monotonic()
    try:
        for i in range(length):
            pipe.stdin.write(render_frame(i, args.folder, size).tobytes())
            if i % 60 == 0:
                print(i, "/", length, round(time.monotonic() - then, 2), flush=True)
    finally:
        pipe.stdin.close()
        if pipe.wait() != 0:
            raise RuntimeError("Encode failed")
    file.replace(dest)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--folder", default="proxy")
    ap.add_argument("--frames", default="")
    ap.add_argument("--output", default="exports/Goldfish.mp4")
    ap.add_argument("--audio", default="work/score.wav")
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--preset", default="medium")
    args = ap.parse_args()
    if args.frames:
        target = Path("work") / (args.folder + "-titles")
        target.mkdir(exist_ok=True)
        for f in map(int, args.frames.split(",")):
            Image.fromarray(frame(f, args.folder, args.width)).save(target / f"{f:04}.png")
    else:
        encode(args)
