"""Generate reusable source textures and type from the Goldfish project files."""

import hashlib
import os
import random
import subprocess
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageSequence

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
os.chdir(HERE)
A = Path("assets")
W = Path("work")
W.mkdir(exist_ok=True)
for font in ["rethink-sans-latin-700", "inter-latin-500", "jetbrains-mono-latin-500"]:
    f = TTFont(ROOT / f"companion/ui/fonts/{font}.woff2")
    f.flavor = None
    f.save(W / (font + ".ttf"))
for name in ["lockup", "lockup-dark"]:
    subprocess.run(
        ["rsvg-convert", "-w", "3000", "-o", W / (name + ".png"), A / (name + ".svg")], check=True
    )
# Use the model shown in the site's interactive case viewer.
case_model = ROOT / "case/exports/case.stl"
case_sha = "7ce000dc6016ad102426c4aea5cad085b86f3f66ec3a141e6b24fe424383cb9c"
mesh = case_model.read_bytes()
if hashlib.sha256(mesh).hexdigest() != case_sha and (ROOT / ".git").exists():
    blob = subprocess.run(
        ["git", "show", "f4dc4d4b72fcf05bc0ec9a5ebd2eb3093fc14372:case/exports/case.stl"],
        capture_output=True,
        check=False,
    )
    if blob.returncode == 0:
        mesh = blob.stdout
if hashlib.sha256(mesh).hexdigest() != case_sha:
    print("Using the checkout’s case. Check its fit before rendering the animation.")
(W / "case.stl").write_bytes(mesh)
for n, fr in enumerate(ImageSequence.Iterator(Image.open(A / "2_scan.webp"))):
    fr.convert("RGB").save(W / f"word{n:02}.png")
# Captured from the web simulator using the project's demo card and sample coin.
for key in ["slide", "signed"]:
    for n, fr in enumerate(ImageSequence.Iterator(Image.open(A / f"{key}.webp"))):
        fr.convert("RGB").save(W / f"{key}{n:02}.png")
qr = Image.open(ROOT / "firmware/sim/samples/mainpsbt_happy_gold_fish_base64.png").convert("RGB")
qr.resize((1656, 1656), Image.Resampling.NEAREST).save(W / "tx.png")
# Silkscreen and pad placement follow assemble/demo.js. Back-view mm.
s = 48
board = Image.new("RGB", (int(35 * s), round(48.2 * s)), (21, 64, 107))
draw = ImageDraw.Draw(board)


def at(x, y):
    return (round((17.5 + x) * s), round((24.1 - y) * s))


def copper(x, y, r, ink):
    draw.ellipse([at(x - r, y + r), at(x + r, y - r)], fill=ink)


def label(x, y, size, t, anchor="mm", color="#e4ecfc"):
    draw.text(
        at(x, y),
        t,
        fill=color,
        font=ImageFont.truetype(str(W / "rethink-sans-latin-700.ttf"), round(s * size)),
        anchor=anchor,
    )


# Surface traces and solder pads are illustrative. Use the same back-view coordinate
# system as the components in stage.py.
def line(points, ink, width):
    draw.line([at(x, y) for x, y in points], fill=ink, width=max(1, round(width * s)), joint="curve")


def outline(x, y, w, h):
    a, b = w / 2, h / 2
    draw.rounded_rectangle(
        (at(x - a, y + b), at(x + a, y - b)),
        radius=round(s * 0.08),
        outline="#b8d5e0",
        width=round(0.085 * s),
    )


rand = random.Random(2350)
for dx in [-1, 1]:
    for k in range(14):
        y = 16.51 - k * 2.54
        for p in (0, 1):
            t = dx * (8.5 + (k % 5) * 0.45) + 0.32 * p
            dy = 1 if k < 6 else -1
            base = y + 0.30 * p
            line(
                [
                    (dx * 15, base),
                    (t, base),
                    (t - dx * 1.35, base + dy * 1.35),
                    (dx * (5.2 + 0.22 * p), base + dy * 1.35),
                    (dx * 2.71, base + dy * 3.0 - 0.12 * p),
                ],
                "#235178",
                0.104,
            )
    for k in range(14):
        y = 11.45 + k * 0.5
        h = 4.46 + 0.158 * abs(k - 6)
        line(
            [(3.69 * dx, y), (h * dx, y), ((h + 1.12) * dx, y + 1.12), ((h + 2.42) * dx, y + 1.12)],
            "#26577c",
            0.095,
        )
        draw.rounded_rectangle(
            (at(3.65 * dx - 0.47, y + 0.119), at(3.65 * dx + 0.47, y - 0.119)), radius=4, fill="#9aafbd"
        )
        draw.rounded_rectangle(
            (
                at(-3.25 + k * 0.5 - 0.119, 14.7 + 3.65 * dx + 0.47),
                at(-3.25 + k * 0.5 + 0.119, 14.7 + 3.65 * dx - 0.47),
            ),
            radius=4,
            fill="#9aafbd",
        )
    for k in range(12):
        start = 0.25 + k * 0.5
        dest = start + 3.8 + 1.9 * dx
        y = -13.92 - 0.24 * k
        line(
            [(start * dx, -13.02), (start * dx, y), (dest * dx, y - 3.1), (dest * dx, y - 4.1)],
            "#205379",
            0.098,
        )
    for k in range(78):
        x = dx * rand.uniform(1, 12.5)
        y = rand.uniform(-18.5, 19.5)
        copper(x, y, 0.125, "#407092")
        copper(x, y, 0.069, "#102e4c")
    for k in range(38):
        x = dx * 16.98
        y = -18 + 0.97 * k
        copper(x, y, 0.115, "#497b98")
        copper(x, y, 0.061, "#112c48")
    for y in [-7.4, -5.7, -4.0, -2.3, 1.1, 2.8]:
        line(
            [(dx * 13.9, y), (dx * 12.7, y), (dx * 11.7, y + 0.97), (dx * 6.2, y + 0.97)], "#245377", 0.115
        )
    for dy in [-1, 1]:
        copper(dx * 14.5, dy * 21.1, 2.38, "#d7ad55")
    for k, txt in enumerate(
        ["3V3", "G", "28", "29", "13", "12", "2", "1", "3", "0", "4", "10", "G", "VBAT"]
        if dx == 1
        else ["", "9", "8", "22", "21", "18", "23", "11", "6", "5", "20", "19", "G", "5V"]
    ):
        copper(dx * 15.24, 16.51 - k * 2.54, 0.9, "#e5ad5c")
        label(dx * 13.2, 16.51 - k * 2.54, 0.97, txt, "rm" if dx == 1 else "lm")
for x, y, w, h in [
    (-9.3, 5, 8.35, 5.95),
    (7.65, -1.5, 8.64, 4.76),
    (7.6, 14.9, 3.8, 3.1),
    (0, -10.85, 17.1, 5.02),
    (0.25, -21.6, 9.52, 7.88),
    (-10.7, -8.4, 3.02, 3.06),
    (10.5, -12.5, 3.03, 3.04),
    (-0.04, -0.6, 3.52, 3.53),
    (9.4, -16.1, 3.63, 3.64),
]:
    outline(x, y, w, h)
for i in [-1, 1]:
    x = 7.65 + i * 2.12
    draw.ellipse([at(x - 0.81, -4.38 + 0.81), at(x + 0.81, -4.38 - 0.81)], outline="#c4dbe3", width=5)
for k in range(24):
    x = 0.5 * k - 5.75
    draw.rounded_rectangle([at(x - 0.134, -12.72), at(x + 0.134, -14)], radius=4, fill="#a9b5b8")
for k in range(8):
    x = 0.8 * k - 2.6
    draw.rounded_rectangle([at(x - 0.18, 3.64), at(x + 0.18, 2.71)], radius=4, fill="#a8b8c2")
label(-8.98, 12.83, 0.92, "WAVESHARE")
label(0, 22.58, 1.51, "RP2350-Touch-LCD-2")
label(0, 20.87, 1.17, "240x320 Pixels")
for x, y, t in [
    (7.7, 1.8, "BAT"),
    (5.53, -4.38, "−"),
    (9.77, -4.38, "+"),
    (-9.6, -19.4, "RST"),
    (9.9, -19.3, "BOOT"),
    (-6.3, -21.6, "PWR"),
    (6.3, -21.6, "CHG"),
]:
    label(x, y, 0.93, t)
board.save(W / "pcb.png")


# Etched IC and the printed, crosshatched side of the flexible ribbon.
# The ribbon text and the end strip are visible on the project's assembly reference.
def print_text(target, pos, text, size, ink):
    target.text(
        pos,
        text,
        font=ImageFont.truetype(str(W / "jetbrains-mono-latin-500.ttf"), size),
        anchor="mm",
        fill=ink,
    )


ic = Image.new("RGB", (640, 640), "#191d21")
etch = ImageDraw.Draw(ic)
print_text(etch, (320, 308), "RP2350", 98, "#747b7c")
print_text(etch, (320, 408), "Raspberry Pi", 48, "#676e71")
etch.rounded_rectangle((142, 190, 498, 202), radius=5, fill="#646b6d")
ic.save(W / "chip.png")
face = Image.new("RGB", (1024, 888), "#cc6824")
ink = ImageDraw.Draw(face)
for i in range(-1024, 2080, 31):
    for sign in (-1, 1):
        ink.line((i, 0, i + sign * 670, 670), fill="#8e461c", width=5)
for k in range(24):
    x = round((0.5 * k - 5.75) / 12.5 * 1024 + 512)
    ink.line((x, 626, x, 567, x * 0.524 + 244, 318, x * 0.524 + 244, 0), fill="#eda13e", width=7)
ink.rectangle((0, 613, 1024, 888), fill="#201f21")
letter = Image.new("RGBA", (420, 325))
pen = ImageDraw.Draw(letter)
for i, text in enumerate(["DC-5M21", "-5640-B", "03-V1"]):
    print_text(pen, (210, 74 + i * 89), text, 81, "#ffe7b0")
letter = letter.transpose(Image.Transpose.ROTATE_270)
face.paste(letter, (351, 32), letter)
face.save(W / "flex.png")
contact = Image.new("RGB", (1024, 888), "#b0591f")
ink = ImageDraw.Draw(contact)
for k in range(24):
    x = round((0.5 * k - 5.75) / 12.5 * 1024 + 512)
    ink.line((x, 760, x, 567, x * 0.52 + 246, 318, x * 0.52 + 246, 0), fill="#df8f32", width=9)
    ink.rounded_rectangle((x - 13, 634, x + 13, 878), radius=6, fill="#ffd76e")
contact.save(W / "contacts.png")
subprocess.run(["rsvg-convert", "-w", "480", "-o", W / "alby.png", A / "alby.svg"], check=True)
