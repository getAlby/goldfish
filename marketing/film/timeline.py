"""Edit timing, in seconds at 30 fps. Boundaries fall on the 120 bpm score."""

FPS = 30
CUTS = [0, 1.5, 4, 5.5, 8.5, 10.5, 13, 14, 17.5, 20, 23.5, 25.5, 28, 31.5, 34.5, 38]
LENGTH = round(CUTS[-1] * FPS)
BEAUTY_END = round(CUTS[-2] * FPS)


def shot(t):
    return next(i for i, edge in enumerate(CUTS[1:]) if t < edge)


def linear(v):
    return max(0, min(1, v))


def ramp(a, b, t):
    return linear((t - a) / (b - a))


def ease(a, b, t):
    v = ramp(a, b, t)
    return v * v * (3 - 2 * v)


def ease5(a, b, t):
    v = ramp(a, b, t)
    return v**3 * (10 + v * (-15 + 6 * v))


def out(a, b, t):
    return 1 - (1 - ramp(a, b, t)) ** 3


def mix(a, b, x):
    return a + (b - a) * x


# Portrait uses the same motions and firmware states, with a different framing
# and a shorter order of shots. Pairs are (portrait start, studio shot).
PORTRAIT = [
    (0, 0),
    (1.5, 1),
    (4, 3),
    (7, 7),
    (10.5, 8),
    (13, 9),
    (15, 10),
    (17, 11),
    (19, 12),
    (22.5, 14),
    (26, None),
]
PORTRAIT_END = round(PORTRAIT[-2][0] * FPS)
PORTRAIT_LENGTH = round(PORTRAIT[-1][0] * FPS)


def portrait_shot(t):
    return next(i for at, i in reversed(PORTRAIT) if t >= at)


def source_time(t, i):
    v = t - next(at for at, j in PORTRAIT if j == i)
    # The two destinations follow the overview in half-second beats.
    if i == 9:
        v = 1.46 * v if v < 1 else 1.46 + (v - 1) * 2.08
    return CUTS[i] + v
