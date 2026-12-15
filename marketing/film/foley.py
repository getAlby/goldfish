"""Build the stereo hardware and transition effects, with no music bed."""

import os
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from timeline import FPS, LENGTH

os.chdir(Path(__file__).resolve().parent)
SR = 48000
T = LENGTH / FPS
N = round(SR * T)
rng = np.random.default_rng(7633)
sine = np.sin
pi = np.pi


def seconds(length):
    return np.arange(round(length * SR)) / SR


def env(t, atk, dec, rel=0.025):
    return (1 - np.exp(-t / atk)) * np.exp(-t / dec) * np.minimum(1, np.maximum(0, (t[-1] - t) / rel))


def filt(a, lo=25, hi=16500, n=2):
    return signal.sosfilt(signal.butter(n, [lo, hi], btype="bandpass", fs=SR, output="sos"), a, axis=0)


def noise(t, lo=40, hi=16000):
    a = filt(rng.normal(size=len(t)), lo, hi)
    return a / max(0.001, a.std())


fx, space, echo = (np.zeros((N, 2)) for i in range(3))


def add(at, wave, level, bus=fx, pan=0, send=0.12, delay=0):
    i = round(at * SR)
    start = max(0, i)
    stop = min(N, i + len(wave))
    if stop <= start:
        return
    sig = wave[start - i : stop - i, None] * level * np.sqrt(np.array([[1 - pan, 1 + pan]]))
    bus[start:stop] += sig
    if send:
        space[start:stop] += sig * send
    if delay:
        echo[start:stop] += sig * delay


def wood(at, f=1120, gain=0.095, pan=0, wet=0.2):
    t = seconds(0.089)
    p = 2 * pi * f * t
    a = (sine(p) + 0.68 * sine(1.59 * p + 0.6) + 0.44 * sine(2.07 * p) + 0.33 * sine(3.43 * p)) * env(
        t, 0.0003, 0.012
    )
    a += 0.36 * noise(t, 950, 9000) * env(t, 0.0004, 0.007)
    add(at, a, gain, fx, pan, wet)


def click(at, pan=0, gain=1):
    wood(at, 510, 0.092 * gain, pan, 0.115)
    wood(at + 0.014, 1830, 0.058 * gain, pan, 0.04)
    wood(at + 0.037, 740, 0.078 * gain, pan, 0.12)
    t = seconds(0.16)
    a = (sine(2 * pi * 98 * t) * 0.58 + noise(t, 145, 1920) * 0.24) * env(t, 0.0007, 0.038)
    add(at + 0.006, a, 0.245 * gain, fx, pan, 0.084)


def sweep(peak, pre=0.49, post=0.14, lo=220, hi=4600, gain=0.035, pan=0.28):
    t = seconds(pre + post)
    w = np.where(t < pre, (t / pre) ** 2, np.exp(-(t - pre) * 4.8 / post))
    low = noise(t, lo, min(hi, lo * 3.1))
    top = noise(t, max(lo, hi / 3), hi)
    a = (0.62 * low + 0.21 * w * top) * w
    add(peak - pre, a, gain, fx, pan, 0.28)
    add(peak - pre + 0.021, a, gain * 0.53, fx, -pan, 0.32)


def shush(at, length, gain, pan=0):
    t = seconds(length)
    w = np.sin(pi * t / length) ** 1.25
    a = (0.21 * noise(t, 4200, 11200) + 0.51 * noise(t, 900, 5700)) * w
    a *= 1 + 0.34 * np.sin(92 * t) + 0.18 * sine(333 * t)
    add(at, a, gain, fx, pan, 0.09)


def bubble(at, f, level=0.07, pan=0):
    t = seconds(0.184)
    a = sine(2 * pi * f * (0.79 * t + 0.012 * (1 - np.exp(-47 * t)))) * env(t, 0.001, 0.030)
    add(at, a, level, fx, pan, 0.41, 0.13)


def down(at, level):
    t = seconds(1.49)
    a = sine(2 * pi * (32 * t + 32 * 0.16 * (1 - np.exp(-t / 0.16)))) * env(t, 0.008, 0.37, 0.31)
    a += noise(t, 41, 95) * env(t, 0.015, 0.33, 0.31) * 0.19
    add(at, a, level, fx, 0, 0.06)


# Mechanical hits, paper, dry relay sounds and the submerged, glassy QR detail.
down(0.016, 0.14)
sweep(0.73, 0.65, 0.38, 1200, 8920, 0.024)
bubble(0.732, 1760, 0.059, -0.2)
sweep(3.045, 0.69, 0.30, 95, 1700, 0.068, 0.56)
sweep(3.26, 0.42, 0.18, 670, 7700, 0.033, -0.5)
click(3.535, 0.38, 0.55)
bubble(3.598, 1090, 0.052, 0.35)
down(2.02, 0.101)
sweep(4, 0.33, 0.31, 90, 1370, 0.063)
wood(4.015, 1740, 0.063)
for i in range(11):
    wood(4.18 + i * 0.105, 920 + 92 * i, 0.019 + 0.009 * (i % 2), -0.4 + 0.076 * i, 0.13)
sweep(5.5, 0.51, 0.22, 132, 4100, 0.057)
click(5.505, 0, 0.74)
click(7.325, 0.24, 0.89)
sweep(8.149, 0.65, 0.22, 123, 6200, 0.061, 0.56)
click(8.126, 0.31, 1.18)
down(8.141, 0.135)
sweep(9.54, 0.56, 0.47, 260, 5120, 0.033)
sweep(10.49, 0.38, 0.23, 93, 2600, 0.061, -0.51)
for i, (d, g) in enumerate(
    [
        (0, 0.088),
        (0.126, 0.072),
        (0.285, 0.063),
        (0.391, 0.071),
        (0.482, 0.071),
        (0.551, 0.045),
        (0.598, 0.032),
    ]
):
    wood(10.84 + d, 920 + 73 * (i % 3), g, 0.42, 0.21)
shush(12.88, 0.39, 0.029, -0.22)
shush(13.22, 0.53, 0.028, -0.43)
shush(13.81, 0.44, 0.022, 0.25)
sweep(13.86, 0.55, 0.35, 134, 1440, 0.031)
wood(15.51, 912, 0.067, 0.33)
for i in range(10):
    bubble(15.786 + i * 0.072, 650 * (1.042**i), 0.030, 0.39)
bubble(16.49, 1244, 0.092, 0.30)
bubble(16.56, 1661, 0.071, 0.21)
click(16.98, 0.37, 0.39)
sweep(17.53, 0.39, 0.189, 171, 4300, 0.054)
for i in range(13):
    wood(17.99 + i * 0.065, 1350 + 104 * i, 0.023, -0.34 + i * 0.057, 0.21)
sweep(19.67, 0.67, 0.22, 165, 5500, 0.066, 0.3)
for i, at in enumerate([20, 21.46, 22.5, 23.5]):
    wood(at, 800 + 64 * i, 0.082, 0.19)
    wood(at + 0.023, 1275, 0.037, 0.27)
sweep(23.52, 0.35, 0.16, 220, 4700, 0.036)
shush(24.26, 1.05, 0.019, 0.14)
sweep(25.37, 0.81, 0.21, 440, 7000, 0.048, 0.5)
click(25.352, 0.24, 0.95)
down(25.515, 0.16)
sweep(25.57, 0.14, 0.56, 89, 4800, 0.048, -0.43)
bubble(25.642, 1290, 0.057, -0.21)
sweep(27.99, 0.27, 0.30, 75, 1260, 0.067)
click(28.637, -0.07, 1.56)
shush(28.72, 0.21, 0.028, -0.51)
sweep(28.89, 0.12, 0.22, 280, 2340, 0.028, -0.56)
for i in range(5):
    bubble(28.87 + i * 0.081, 1160 * 2 ** (-i * 0.43), 0.022 * (1 - i * 0.12), 0.4 - 0.141 * i)
tt = seconds(0.59)
add(
    28.64,
    sine(2 * pi * (63 * tt + 47 * (1 - np.exp(-5.4 * tt)))) * env(tt, 0.008, 0.113),
    0.068,
    fx,
    -0.16,
    0.33,
)
down(28.66, 0.102)
sweep(31.5, 0.50, 0.29, 121, 3700, 0.062)
for k in range(4):
    wood(31.62 + 0.122 * k, 480 + 180 * k, 0.064, -0.6 + 0.40 * k, 0.29)
sweep(34.15, 0.474, 0.38, 265, 6410, 0.052)
for i in range(15):
    bubble(34.30 + i * 0.067, 720 * (1.058**i), 0.016 + 0.012 * (i % 2), 0.55 - i * 0.065)
wood(35.23, 1490, 0.053, -0.27, 0.28)

# Stereo 3/16 delays and a diffuse, filtered convolution tail.
reflections = np.zeros_like(space)
for k, g in enumerate([0.91, 0.54, 0.38, 0.19]):
    shift = round(0.375 * (1 + k) * SR)
    reflections[shift:] += g * echo[:-shift, :: (-1 if k % 2 == 0 else 1)]
space += 0.37 * reflections
tail = seconds(2.26)
reverb = np.zeros_like(space)
for ch in range(2):
    ir = noise(tail, 270, 6780) * np.exp(-tail * 2.85) * np.minimum(1, tail * 58)
    ir[: int(0.018 * SR)] = 0
    ir /= np.linalg.norm(ir)
    reverb[:, ch] = signal.fftconvolve(space[:, ch], ir)[:N]
time = seconds(T)


def line(points):
    return np.interp(time, *zip(*points))[:, None]


wet = (
    reverb
    * 0.41
    * line([(0, 0.9), (26, 1), (28.61, 0.96), (28.76, 0.18), (30.1, 0.15), (31.28, 1), (38, 1)])
)


def edit_stem(wave, cuts, duration):
    dst = np.zeros((round(SR * duration), 2))
    for k, (at, source, cross) in enumerate(cuts):
        start = round(SR * at)
        pos = round(SR * source)
        overlap = round(SR * cross)
        if k + 1 < len(cuts):
            next_at, _, next_cross = cuts[k + 1]
            end = min(len(dst), round(SR * (next_at + next_cross)))
        else:
            end = len(dst)
        n = end - start
        a = np.ones((n, 1))
        if overlap:
            a[:overlap, 0] = 0.5 - 0.5 * np.cos(np.linspace(0, pi, overlap))
        dst[start:end] = dst[start:end] * (1 - a) + wave[pos : pos + n] * a
    return dst


def effects():
    # Keep sync with the camera blocking and with both address checks on the short timeline.
    long = fx + 0.32 * reflections + 0.79 * wet
    cues = [
        (0, 0, 0),
        (3.68, 5.18, 0.108),
        (6.757, 13.757, 0.108),
        (13.75, 21.25, 0.124),
        (14.225, 22.225, 0.134),
        (14.688, 23.188, 0.098),
        (18.739, 27.739, 0.113),
        (21.741, 33.741, 0.199),
    ]
    short = edit_stem(long, cues, 26)
    return long, short


if __name__ == "__main__":
    Path("work").mkdir(exist_ok=True)
    for name, stereo in zip(("foley", "foley-portrait"), effects()):
        sf.write("work/" + name + ".wav", stereo, SR, subtype="FLOAT")
