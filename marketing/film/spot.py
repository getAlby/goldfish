"""On purpose. A 15-second, 4:5 cut from the square orbit and the portrait camera."""

import argparse
from pathlib import Path

import cv2 as cv
import numpy as np
import soundfile as sf
from PIL import Image, ImageFilter

from finish import (
    BODY,
    DIM,
    INK,
    ORANGE,
    TANGERINE,
    WHITE,
    background,
    bitmap,
    composite,
    encode,
    grain,
    paste,
)
from portrait import brand, stream, type_line
from score import SR, arrange, filtered, master, samples, shape, take
from timeline import FPS, ease, out

LENGTH = 15 * FPS
AUDIO = Path("work/score-spot.wav")
CUTS = (
    (135, 9, 390, 20.0),  # each destination gets its own beat
    (195, 10, 480, 24.5),  # slide
    (225, 11, 510, 25.5),  # two seconds, all eight signed QR fragments
    (285, 12, 570, 28.0),  # power
)


def soundtrack(source, gain):
    music = arrange(
        take(source),
        15,
        [(0, 7, 0), (1, 16, 0.02), (6.5, 1.5, 0.025), (7.5, 28, 0.02), (12.5, 35, 0.013)],
    )
    low = shape(
        len(music),
        [
            (0, 0.05),
            (0.32, 0),
            (6.22, 0),
            (6.56, 0.92),
            (7.21, 0.77),
            (7.42, 0),
        ],
    )
    music += low * (filtered(music, 495) - music)
    music *= shape(
        len(music),
        [
            (0, 0),
            (0.003, 0.89),
            (0.94, 0.87),
            (0.996, 0.62),
            (1.01, 1),
            (3.83, 1),
            (3.97, 0.77),
            (4.11, 0.78),
            (4.46, 1),
            (6.21, 1),
            (6.61, 0.68),
            (7.27, 0.58),
            (7.34, 0),
            (7.48, 0),
            (7.5, 1),
            (10.02, 0.94),
            (10.132, 0.86),
            (10.142, 0),
            (12.48, 0),
            (12.50, 1),
            (14.46, 1),
            (14.97, 0),
        ],
    )
    # Extract the matching dry clicks and swishes from the original sound design.
    effects, rate = sf.read("work/foley.wav", dtype="float32")
    assert rate == SR
    bed = np.zeros_like(music)

    def cue(at, start, span, gain=1.0, fade=0.03):
        segment = effects[samples(start) : samples(start) + samples(span)]
        env = shape(len(segment), [(0, 0), (fade, 1), (span - fade, 1), (span, 0)])
        bed[samples(at) : samples(at) + len(segment)] += segment * env * gain

    cue(0, 0, 0.55, 0.69, 0.002)
    cue(0.35, 7.17, 0.4)
    cue(0.51, 7.60, 0.95)
    cue(1.9, 0.30, 0.61)
    cue(2.62, 8.92, 1.06, 1.16)
    cue(3.225, 2.795, 0.99)
    cue(4.16, 19.66, 0.65)
    cue(5.31, 21.27, 0.48)
    cue(5.81, 22.31, 0.43)
    cue(6.26, 23.26, 0.69)
    cue(6.61, 24.61, 1.86)
    cue(9.12, 27.62, 2.68)
    cue(12.05, 33.72, 1.57, 1.08)
    cue(13.04, 35.10, 1.86)
    mix = master(music * gain, bed, 1)
    sf.write("work/foley-spot.wav", bed, SR, subtype="FLOAT")
    sf.write("work/music-spot.wav", music * gain, SR, subtype="FLOAT")
    sf.write(AUDIO, mix, SR, subtype="PCM_24")
    print(AUDIO, len(mix) / SR, round(float(np.max(abs(mix))), 4))


def gate(width):
    return width, width * 5 // 4


def crop(im, width, top):
    ratio = width / 1080
    y = round(ratio * top)
    return im.crop((0, y, width, y + width * 5 // 4))


def part(folder, n, width, square=False):
    image = Image.open(Path("work") / folder / f"{n:04}.png").convert("RGBA")
    size = (width, width if square else width * 16 // 9)
    if image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def opening(n, folder, width):
    t = n / FPS
    device = part(folder, 105 + n, width, True)
    layer = Image.new("RGBA", gate(width))
    layer.paste(device, (0, round(width * (0.282 - 0.032 * ease(2.84, 4.32, t)))))
    backdrop = background(5.55 + t * 0.56, 3, 640)
    field = cv.resize(backdrop[:, 164:452], gate(width), interpolation=cv.INTER_CUBIC)
    im = composite(field, layer, 3, 5.75, stream)
    # Lift the first phrase on each backbeat to leave room for the punch line.
    y = 124 + 13 * (1 - ease(1.71, 3.95, t))
    second = 45 * (1 - ease(0.61, 1.0, t))
    first = 86 * (1 - ease(0.08, 0.49, t)) + second
    type_line(im, "A bitcoin signer", y + first, 88, INK, t, -0.23, 4.43)
    type_line(im, "with the memory", y + 92 + second, 88, INK, t, 0.34, 4.43)
    type_line(im, "of a goldfish.", y + 186, 94, TANGERINE, t, 0.92, 4.43)
    return im


def sparks(im, t, i):
    if i == 12:
        stream(im, t, i, clearance=0.317)


def demonstration(n, folder, width):
    t = n / FPS
    start, i, src, at = next(cut for cut in reversed(CUTS) if n >= cut[0])
    offset = n - start
    st = at + offset / FPS
    layer = part(folder, src + offset, width)
    if i == 12 and t > 11:
        # Widen the gate as the cable leaves. The glass needs room on all four sides.
        scale = 1 - 0.065 * ease(11, 11.55, t)
        small = layer.resize(tuple(round(x * scale) for x in layer.size), Image.Resampling.LANCZOS)
        layer = Image.new("RGBA", layer.size)
        layer.paste(small, (round(width * 0.5 * (1 - scale)), round(width * 1.046 * (1 - scale))))
    bg = background(st, i, 640)
    cx = {9: 415, 10: 320, 11: 320, 12: 443}[i]
    bg = cv.resize(bg[:, cx - 150 : cx + 150], layer.size, interpolation=cv.INTER_CUBIC)
    im = composite(bg, layer, i, st, sparks)
    if i == 9:
        im = crop(im, width, 354 - 31 * offset / 60)
        type_line(im, "Check the details.", 138, 83, WHITE, t, 4.5, 6.5)
    if i == 10:
        im = crop(im, width, 440 + 98 * ease(6.5, 7.47, t))
    if i == 11:
        im = crop(im, width, 342 + 24 * ease(7.97, 8.67, t))
        type_line(im, "Goldfish signs.", 123, 84, INK, t, 7.79, 9.5)
        type_line(im, "Your wallet sends.", 211, 84, TANGERINE, t, 7.91, 9.5)
    if i == 12:
        im = crop(im, width, 194 + 187 * ease(10.27, 11.21, t))
        type_line(im, "Unplug it.", 111, 84, WHITE, t, 11.06, 12.5)
        type_line(im, "It forgets your seed.", 199, 86, ORANGE, t, 11.22, 12.5)
    return im


def signoff(n, folder, width):
    t = n / FPS
    s = width / 1080
    y = 491
    w = 838
    k = (n - 375) / FPS
    bg = background(34.5 + k, 14, 640)
    im = Image.fromarray(
        cv.resize(bg[:, 176:464], gate(width), interpolation=cv.INTER_CUBIC).clip(0, 255).astype("uint8")
    )
    fade = ease(0.67, 1.01, k)
    if fade < 1:
        layer = part(folder + "-logo", 678 + n - 375, width)
        layer = crop(layer, width, 772 - y)
        sh = layer.getchannel("A").resize((216, 270)).filter(ImageFilter.GaussianBlur(5))
        sh = sh.point(lambda p: round(p * 0.21 * (1 - fade)))
        shade = Image.new("RGBA", im.size, (17, 31, 42))
        shade.putalpha(sh.resize(im.size, Image.Resampling.BILINEAR))
        paste(im, shade, round(10 * s), round(32 * s))
        paste(im, layer, 0, 0)
        r = out(0.25, 0.87, k)
        if r > 0:
            src = bitmap("lockup")
            name = src.crop((round(105 * src.width / 293.26), 0, src.width, src.height))
            glyph = name.resize(
                (round(name.width * s * w / 3000), round(name.height * s * w / 3000)),
                Image.Resampling.LANCZOS,
            )
            paste(im, glyph, (540 - w / 2 + 105 * w / 293.26 + 76 * (1 - r)) * s, (y - w * 0.1) * s, r)
    if fade > 0:
        brand(im, "lockup", 540, y, w, fade)
    type_line(im, "On purpose.", 704, 106, TANGERINE, t, 13.07, 16)
    type_line(im, "goldfish.getalby.com", 846, 55, DIM, t, 13.32, 16, face=BODY, track=-0.02)
    type_line(im, "by", 1168, 40, DIM, t, 13.43, 16, x=484, align="right", face=BODY, track=-0.01, rise=0)
    brand(im, "alby", 581, 1156, 145, ease(13.43, 13.64, t))
    return im


def spot(n, folder="mobile", width=1080, orbit="orbit"):
    if n < 135:
        im = opening(n, orbit, width)
    elif n < 375:
        im = demonstration(n, folder, width)
    else:
        im = signoff(n, folder, width)
    return grain(im, n)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--folder", default="mobile")
    parser.add_argument("--orbit", default="orbit")
    parser.add_argument("--frames", default="")
    parser.add_argument("--output", default="exports/Goldfish-On-Purpose.mp4")
    parser.add_argument("--audio", default=str(AUDIO))
    parser.add_argument("--take", type=Path, default=Path("work/music/Click.mp3"))
    parser.add_argument("--gain", type=float, default=0.89)
    parser.add_argument("--mix", action="store_true")
    parser.add_argument("--crf", type=int, default=16)
    parser.add_argument("--preset", default="slow")
    args = parser.parse_args()
    args.title = "Goldfish | On purpose."
    if args.mix:
        soundtrack(args.take, args.gain)
    elif args.frames:
        target = Path("work/spot-titles")
        target.mkdir(exist_ok=True)
        for f in map(int, args.frames.split(",")):
            Image.fromarray(spot(f, args.folder, args.width, args.orbit)).save(target / f"{f:04}.png")
    else:
        encode(args, lambda n, d, w: spot(n, d, w, args.orbit), LENGTH, gate(args.width)[1])
