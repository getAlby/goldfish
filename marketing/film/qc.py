"""Decode a finished film, verify its streams and check picture continuity."""

import argparse
import itertools
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import cv2 as cv
import numpy as np
import zxingcpp
from PIL import Image, ImageSequence

from timeline import FPS, LENGTH, PORTRAIT_LENGTH


def decode(path, filters, shape, decoder=()):
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "4",
        *decoder,
        "-i",
        path,
        "-filter_threads",
        "3",
        "-vf",
        filters,
        "-an",
        "-f",
        "rawvideo",
        "-",
    ]
    return np.frombuffer(subprocess.check_output(cmd), np.uint8).reshape((-1, *shape))


def check_loop(path, video):
    web = video["codec_name"] == "vp9"
    prores = video["codec_name"] == "prores"
    matte = web or prores
    if web:
        assert video["tags"]["ALPHA_MODE"] == "1"
    elif prores:
        assert video["profile"] == "4444" and video["pix_fmt"].startswith("yuva444p")
    else:
        assert video["codec_name"] == "h264"
    assert Fraction(video["r_frame_rate"]) == FPS
    assert video["color_space"] == "bt709"
    # The default FFmpeg VP9 decoder ignores the alpha plane, so select libvpx explicitly.
    prefix = "alphaextract," if matte else ""
    decoder = ["-c:v", "libvpx-vp9"] if web else []
    frames = decode(path, prefix + "scale=256:256:flags=area,format=gray", (256, 256), decoder)
    assert len(frames) == 8 * FPS
    if matte:
        solid = np.mean(frames > 238, axis=(1, 2))
        clear = np.mean(frames < 16, axis=(1, 2))
        assert np.min(solid) > 0.03 and np.min(clear) > 0.23
        print(f"Transparent pixels  {clear.min():.1%} to {clear.max():.1%}")
    delta = np.abs(np.diff(frames.astype("float32"), axis=0, append=frames[:1])).mean(axis=(1, 2))
    nearby = np.median(np.r_[delta[-5:-1], delta[0:4]])
    print(
        f"{path.name}  {video['width']} × {video['height']}  240 frames  8 s  {path.stat().st_size / 1e6:.1f} MB"
    )
    print(f"Wrap delta {delta[-1]:.3f} versus nearby motion {nearby:.3f}.")
    assert 0.12 * nearby <= delta[-1] <= 2.4 * nearby, "orbit seam"
    assert np.min(delta) > 0.05, "stalled orbit"


def qr_codes(path, mobile, spot=False):
    # Compare data rather than screenshots, including all eight primary UR fragments.
    def read(im):
        return zxingcpp.read_barcodes(im, formats=zxingcpp.BarcodeFormat.QRCode)

    refs = {read(Image.open("work/tx.png").convert("RGB"))[0].bytes: 0}
    for i, frame in enumerate(ImageSequence.Iterator(Image.open("assets/signed.webp"))):
        payload = read(frame.convert("RGB"))[0].bytes
        assert payload.startswith(f"UR:CRYPTO-PSBT/{i + 1}-8/".encode("ascii"))
        refs[payload] = i + 1
    matches = {index: 0 for index in refs.values()}
    sequence = []
    ranges = [(315, 374), (510, 572)] if mobile else [(525, 584), (765, 844)]
    if spot:
        # This edit opens on the mechanism, then joins the user flow at Review.
        ranges = [(225, 285)]
    cap = cv.VideoCapture(str(path))
    try:
        for a, b in ranges:
            cap.set(cv.CAP_PROP_POS_FRAMES, a)
            for _ in range(a, b):
                ok, im = cap.read()
                assert ok
                for decoded in read(cv.cvtColor(im, cv.COLOR_BGR2GRAY)):
                    idx = refs[decoded.bytes]
                    matches[idx] += 1
                    if not sequence or sequence[-1] != idx:
                        sequence.append(idx)
    finally:
        cap.release()
    print(
        "Decoded matches",
        matches[0],
        "input frames and",
        sum(v for k, v in matches.items() if k > 0),
        "signed frames. Primary fragments",
        sum(matches[k] > 0 for k in range(1, 9)),
        "of 8.",
    )
    expected = list(range(1 if spot else 0, 9))
    assert sequence[: len(expected)] == expected, "QR content or order changed"


def check_upload(path):
    """Measure worst rolling second including stereo audio in the 1080p sharing copy."""
    data = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_packets",
            "-show_entries",
            "packet=dts_time,size",
            "-of",
            "json",
            path,
        ]
    )
    packets = sorted((float(p["dts_time"]), int(p["size"])) for p in json.loads(data)["packets"])
    first = total = peak = 0
    for at, size in packets:
        total += size
        while packets[first][0] <= at - 1:
            total -= packets[first][1]
            first += 1
        peak = max(peak, total)
    print(f"Peak rolling second including audio  {peak * 8 / 1e6:.2f} Mbps")
    assert peak * 8 < 25_000_000 and path.stat().st_size < 512_000_000


def check_opening(path, mobile):
    """The logo and both lines must stay put until the cover starts to fade."""
    regions = (
        [(210, 108, 870, 265), (255, 275, 825, 388), (130, 395, 950, 471)]
        if mobile
        else [(55, 148, 468, 248), (55, 250, 426, 329), (55, 334, 466, 390)]
    )
    cap = cv.VideoCapture(str(path))
    samples = [[] for _ in regions]
    refs = []
    try:
        for i in range(round(2.4 * FPS)):
            ok, frame = cap.read()
            assert ok
            scale = frame.shape[1] / (1080 if mobile else 960)
            for k, box in enumerate(regions):
                l, t, r, b = [round(x * scale) for x in box]
                band = cv.cvtColor(frame[t:b, l:r], cv.COLOR_BGR2GRAY)
                center = band[3:-3, 3:-3]
                if not i:
                    ink = center > 140
                    assert np.count_nonzero(ink) > center.size * 0.02, "missing opening artwork"
                    refs.append((center.copy(), ink))
                patch, ink = refs[k]
                match = cv.matchTemplate(band, patch, cv.TM_CCOEFF_NORMED)
                _, peak, _, location = cv.minMaxLoc(match)
                assert location == (3, 3) and peak > 0.97, f"opening artwork {k} moved at frame {i}"
                samples[k].append(float(center[ink].mean()))
    finally:
        cap.release()
    spread = np.ptp(samples, axis=1)
    print("Fixed opening logo and both lines,", len(samples[0]), "frames. Luma ranges", spread.round(2))
    assert np.max(spread) < 5, "opening artwork flickered"


def check_sound(path, mobile, spot=False):
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        path,
        "-vn",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-f",
        "f32le",
        "-",
    ]
    decoded = np.frombuffer(subprocess.check_output(cmd), np.float32).reshape(-1, 2)
    drop = 10.14 if spot else (19.64 if mobile else 28.64)

    def level(start, end):
        sample = decoded[round(start * 48000) : round(end * 48000)]
        return 10 * np.log10(1e-14 + np.mean(sample**2))

    before = level(drop - 0.51, drop - 0.01)
    gap = level(drop + 1.24, drop + 1.86) if spot else level(drop + 1.66, drop + 2.25)
    after = level(drop + 2.88, drop + 3.44)
    print(f"RMS around unplug  {before:.1f} / {gap:.1f} / {after:.1f} dBFS")
    assert max(np.abs(decoded).max(axis=0)) < 0.99, "audio clipping"
    assert gap < min(before, after) - 29, "unplug is no longer quiet"
    assert min(before, after) > -30, "music missing"


def inspect(path):
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path]
        )
    )
    video = info["streams"][0]
    if video["width"] == video["height"]:
        assert len(info["streams"]) == 1
        assert abs(float(info["format"]["duration"]) - 8) < 0.001
        return check_loop(path, video)
    video, sound = info["streams"]
    w, h = video["width"], video["height"]
    is_mobile = w < h
    is_spot = w * 5 == h * 4
    count = 15 * FPS if is_spot else (PORTRAIT_LENGTH if is_mobile else LENGTH)
    if not is_spot:
        assert w * 16 == h * 9 if is_mobile else w * 9 == h * 16
    assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
    assert all(video[key] == "bt709" for key in ("color_space", "color_transfer", "color_primaries"))
    assert Fraction(video["avg_frame_rate"]) == FPS
    assert int(video["nb_frames"]) == count
    assert sound["codec_name"] == "aac" and int(sound["sample_rate"]) == 48000 and sound["channels"] == 2
    for s in (video, sound):
        assert abs(float(s["duration"]) - count / FPS) < 0.001
    with path.open("rb") as file:
        header = file.read(262144)
        assert b"moov" in header and (b"mdat" not in header or header.find(b"moov") < header.find(b"mdat"))
    print(f"{path.name}  {w} × {h}, {count} frames, {count / FPS:g} s, {path.stat().st_size / 1e6:.1f} MB")
    shape = (240, 192) if is_spot else ((256, 144) if is_mobile else (144, 256))
    movie = decode(path, f"scale={shape[1]}:{shape[0]}:flags=area,format=gray", shape)
    assert len(movie) == count
    low = movie.std(axis=(1, 2))
    changes = np.abs(np.diff(movie.astype("int16"), axis=0)).mean(axis=(1, 2))
    # The last two seconds intentionally settle to still artwork.
    static = [(i, float(value)) for i, value in enumerate(changes[: -2 * FPS]) if value < 0.18]
    positions = itertools.count()
    runs = [
        list(block) for _, block in itertools.groupby(static, key=lambda pair: pair[0] - next(positions))
    ]
    print("Lowest picture contrast", round(float(low.min()), 2), "at", int(low.argmin()))
    print("Quiet holds (>9 frames) before end card", [(g[0][0], g[-1][0]) for g in runs if len(g) > 9])
    print(
        "Biggest frame changes",
        sorted((int(i), round(float(changes[i]), 1)) for i in np.argsort(changes)[-12:]),
    )
    assert np.min(low) > 1, "possible blank frame"
    if (w, h) == (1920, 1080):
        check_upload(path)
    if not is_spot:
        check_opening(path, is_mobile)
    qr_codes(path, is_mobile, is_spot)
    check_sound(path, is_mobile, is_spot)
    meter = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-xerror",
            "-i",
            path,
            "-vn",
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    stats = meter.stderr.decode().split("Summary:")[-1].splitlines()
    print(" ".join(line.strip() for line in stats if "LUFS" in line and "I:" in line or "Peak:" in line))
    print()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("paths", nargs="+", type=Path)
    for path in p.parse_args().paths:
        inspect(path)
