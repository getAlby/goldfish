"""Conform the chosen ElevenLabs Music v2.5 take to the two edits. No network access."""

import argparse
import os
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from timeline import FPS, LENGTH, PORTRAIT_LENGTH

SR = 48000
os.chdir(Path(__file__).resolve().parent)


def samples(time):
    return round(time * SR)


def shape(length, points):
    t, level = zip(*points)
    return np.interp(np.arange(length), np.array(t) * SR, level).astype(np.float32)[:, None]


def take(path):
    # Decode straight to floating point, preserving MP3 intersample overs.
    stream = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", path, "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"]
    )
    x = np.frombuffer(stream, np.float32).reshape(-1, 2)
    if len(x) < samples(34.5):
        raise ValueError("This edit needs the selected 38-second take")
    # Keep the low end in the centre and make room for the mechanical sounds.
    side = (x[:, :1] - x[:, 1:]) / 2
    wide = signal.sosfilt(signal.butter(2, 185, "highpass", fs=SR, output="sos"), side, axis=0)
    return (x + 0.39 * wide * np.array([[1, -1]])).astype(np.float32)


def arrange(src, seconds, cues):
    """Match the backbeat before each cut with a short crossfade ahead of the transient."""
    result = np.zeros((samples(seconds), 2), np.float32)
    for start, source, overlap in cues:
        pos = samples(start - overlap)
        offset = samples(source - overlap + 0.011)
        n = min(len(src) - offset, len(result) - pos)
        incoming = src[offset : offset + n].copy()
        if overlap:
            k = samples(overlap)
            w = ((1 - np.cos(np.linspace(0, np.pi, k))) / 2)[:, None]
            incoming[:k] = incoming[:k] * w + result[pos : pos + k] * (1 - w)
        result[pos : pos + n] = incoming
    return result


def filtered(clip, cutoff):
    return signal.sosfilt(signal.butter(2, cutoff, "lowpass", fs=SR, output="sos"), clip, axis=0).astype(
        np.float32
    )


def arrange_wide(src):
    music = arrange(
        src,
        LENGTH / FPS,
        [
            (0, 14, 0),  # opening bass answer
            (2, 8, 0.019),  # the lens turns into the front face
            (4, 2, 0.025),  # drums alone for the board travelling past
            (5.5, 6, 0.029),  # bass locks back in with the assembly
            (17.5, 16, 0.022),  # scan the unsigned QR
            (25.5, 24, 0.021),  # slide confirmed
            (31.5, 28, 0.011),  # four cases, cut to the final stab on the wordmark
        ],
    )
    low = shape(
        len(music),
        [
            (0, 1),
            (0.34, 0.91),
            (0.82, 0.08),
            (1.2, 0),
            (23.31, 0),
            (23.58, 0.81),
            (24.8, 0.89),
            (25.37, 0),
        ],
    )
    music += low * (filtered(music, 460) - music)
    music *= shape(
        len(music),
        [
            (0, 0),
            (0.004, 0.95),
            (1.54, 0.99),
            (1.86, 0.80),
            (2, 1),
            (3.97, 1),
            (4, 0.9),
            (5.4, 0.9),
            (5.51, 1.01),
            (7.17, 1),
            (7.94, 0.76),
            (8.11, 0.42),
            (8.245, 0.32),
            (8.49, 0.97),
            (8.51, 1.025),
            (10.46, 1.01),
            (10.81, 0.80),
            (11.3, 0.80),
            (11.62, 1.03),
            (12.79, 1),
            (14, 1.01),
            (15.36, 0.98),
            (15.78, 0.78),
            (16.41, 0.78),
            (16.72, 0.96),
            (17.51, 1.025),
            (19.92, 0.94),
            (23.33, 0.99),
            (23.6, 0.79),
            (24.95, 0.75),
            (25.22, 0.61),
            (25.34, 0.0),
            (25.46, 0),
            (25.5, 1.04),
            (27.91, 1),
            (28.5, 0.87),
            (28.632, 0.85),
            (28.642, 0),
            (31.485, 0),
            (31.5, 1.03),
            (35.36, 1.02),
            (35.51, 1),
            (36.97, 1),
            (37.97, 0),
        ],
    )
    return music


def arrange_mobile(src):
    music = arrange(
        src,
        PORTRAIT_LENGTH / FPS,
        [
            (0, 14, 0),
            (2, 8, 0.019),
            (4, 6, 0.018),
            (7, 13, 0.022),
            (10.5, 16, 0.022),
            (17, 24, 0.022),
            (22.5, 30, 0.014),
        ],
    )
    low = shape(
        len(music),
        [
            (0, 1),
            (0.34, 0.91),
            (0.82, 0.08),
            (1.2, 0),
            (14.84, 0),
            (15.10, 0.81),
            (16.3, 0.89),
            (16.87, 0),
        ],
    )
    music += low * (filtered(music, 460) - music)
    music *= shape(
        len(music),
        [
            (0, 0),
            (0.004, 0.95),
            (1.54, 0.99),
            (1.86, 0.8),
            (2, 1),
            (3.97, 1),
            (4, 0.9),
            (5, 0.99),
            (5.8, 1),
            (6.45, 0.96),
            (7.23, 1),
            (7.5, 1.01),
            (8.51, 0.85),
            (9.42, 0.78),
            (9.72, 1.01),
            (10.5, 1.035),
            (13, 0.94),
            (14.8, 0.99),
            (15.1, 0.79),
            (16.45, 0.75),
            (16.72, 0.61),
            (16.82, 0),
            (16.96, 0),
            (17, 1.04),
            (18.9, 1),
            (19.48, 0.88),
            (19.632, 0.85),
            (19.642, 0),
            (22.485, 0),
            (22.5, 1.04),
            (24.51, 1),
            (25.41, 1),
            (25.98, 0),
        ],
    )
    return music


def master(bed, foley, gain, *, stems=False):
    mix = bed * 0.96 + foley * 1.55
    # Short, stereo-linked lookahead guard for the percussive accents.
    hpf = signal.butter(2, 27, btype="highpass", fs=SR, output="sos")
    mix = signal.sosfilt(hpf, mix, axis=0) * gain
    peak = ndimage.maximum_filter1d(np.abs(mix).max(axis=1), samples(0.048))
    limit = np.minimum(1, 0.775 / np.maximum(peak, 0.001))
    smoothed = ndimage.gaussian_filter1d(limit[::48], 4)
    envelope = np.interp(np.arange(len(mix)) / 48, np.arange(len(smoothed)), smoothed)
    mix *= envelope[:, None]
    assert np.abs(mix).max() < 0.9
    if stems:
        # Use the same gain reduction for both elements. Keep the effects
        # isolated, including the reverb tail, when muting the music track.
        effects = signal.sosfilt(hpf, foley * 1.55, axis=0) * gain * envelope[:, None]
        return mix, effects
    return mix


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--take", type=Path, default=Path("work/music/Break.mp3"))
    parser.add_argument("--target", type=Path, default=Path("work"))
    parser.add_argument("--gain", type=float, default=1.015)
    args = parser.parse_args()
    args.target.mkdir(exist_ok=True, parents=True)
    source = take(args.take)
    for suffix, arrangement in [("", arrange_wide), ("-portrait", arrange_mobile)]:
        bed = arrangement(source)
        effect, rate = sf.read(f"work/foley{suffix}.wav", dtype="float32")
        assert rate == SR and bed.shape == effect.shape
        mix = master(bed, effect, args.gain)
        for tag, wave in (("music", bed), ("score", mix)):
            dest = args.target / f"{tag}{suffix}.wav"
            temp = dest.with_name("." + dest.name)
            sf.write(temp, wave, SR, subtype="PCM_24" if tag == "score" else "FLOAT")
            temp.replace(dest)
            print(dest, len(wave) / SR, round(float(np.max(abs(wave))), 4))
