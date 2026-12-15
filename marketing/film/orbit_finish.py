"""Finish the continuous orbit as a silent square film and an alpha WebM."""

import argparse
import subprocess
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image

from finish import grain
from timeline import FPS

TOTAL = FPS * 8


def paper(layer, n):
    s = layer.width
    y, x = np.mgrid[0:320, 0:320].astype(np.float32) / 320
    theta = (2 * np.pi / TOTAL) * n
    field = np.exp(-(((x - 0.45 - 0.14 * np.sin(theta)) / 0.97) ** 2) - ((y - 0.24) / 0.78) ** 2)
    base = np.array([211.0, 222.0, 230.0], dtype=np.float32) + field[..., None] * np.array(
        [41.0, 31.0, 23.0], dtype=np.float32
    )
    a = np.asarray(layer.getchannel("A").resize((320, 320), Image.Resampling.BILINEAR), np.float32) / 255
    s1 = cv.GaussianBlur(cv.warpAffine(a, np.float32([[1, 0, 9], [0, 1, 16]]), (320, 320)), (0, 0), 12.8)
    s2 = cv.GaussianBlur(cv.warpAffine(a, np.float32([[1, 0, 13], [0, 1, 34]]), (320, 320)), (0, 0), 24)
    base *= 1 - (0.126 * s1 + 0.15 * s2)[..., None]
    im = Image.fromarray(cv.resize(base, (s, s), interpolation=cv.INTER_CUBIC).clip(0, 255).astype("uint8"))
    im.paste(layer, (0, 0), layer.getchannel("A"))
    return grain(im, n)


def bleed_edges(layer):
    # Prevent a dark fringe where 4:2:0 chroma samples cross the silhouette.
    rgba = np.array(layer)
    a = rgba[:, :, 3]
    outside = (a <= 4) & (cv.dilate(a, np.ones((5, 5), np.uint8)) > 4)
    if outside.any():
        extended = cv.dilate(rgba[:, :, :3], np.ones((5, 5), np.uint8))
        rgba[outside, :3] = extended[outside, :3]
    return rgba


def export(folder, target, alpha):
    size = Image.open(folder / "0000.png").width
    fmt = "rgba" if alpha else "rgb24"
    master = target.suffix == ".mov"
    output = "yuva444p10le" if master else ("yuva420p" if alpha else "yuv420p")
    conversion = (
        "scale=out_color_matrix=bt709:out_range=tv,format="
        + output
        + ",setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited"
    )
    options = [
        "-f",
        "rawvideo",
        "-pix_fmt",
        fmt,
        "-s",
        f"{size}x{size}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        conversion,
    ]
    if master:
        options += [
            "-c:v",
            "prores_ks",
            "-profile:v",
            "4444",
            "-alpha_bits",
            "16",
            "-movflags",
            "+faststart",
        ]
    elif alpha:
        options += [
            "-c:v",
            "libvpx-vp9",
            "-crf",
            "19",
            "-b:v",
            "0",
            "-auto-alt-ref",
            "0",
            "-row-mt",
            "1",
            "-cpu-used",
            "2",
            "-metadata:s:v:0",
            "alpha_mode=1",
        ]
    else:
        options += [
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "16",
            "-x264-params",
            "colorprim=bt709:transfer=bt709:colormatrix=bt709",
            "-movflags",
            "+faststart",
        ]
    options += [
        "-g",
        "60",
        "-threads",
        "6",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-metadata",
        "title=Goldfish | Continuous orbit",
        "-metadata",
        "artist=Alby",
    ]
    file = target.with_name("." + target.name)
    proc = subprocess.Popen(["ffmpeg", "-v", "warning", "-y", *options, str(file)], stdin=subprocess.PIPE)
    try:
        for i in range(TOTAL):
            layer = Image.open(folder / f"{i:04}.png").convert("RGBA")
            pixels = bleed_edges(layer) if alpha else paper(layer, i)
            proc.stdin.write(pixels.tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Orbit encoding failed")
    file.replace(target)
    print(target, target.stat().st_size, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--folder", default="orbit")
    p.add_argument("--target", type=Path, default=Path("exports"))
    opts = p.parse_args()
    opts.target.mkdir(exist_ok=True, parents=True)
    for alpha, filename in [
        (False, "Goldfish-Orbit.mp4"),
        (True, "Goldfish-Orbit-Alpha.webm"),
        (True, "Goldfish-Orbit-Alpha.mov"),
    ]:
        export(Path("work") / opts.folder, opts.target / filename, alpha)
