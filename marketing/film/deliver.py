"""Make the sharing copy, stills, accessibility files and private edit package."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import soundfile as sf
from PIL import Image

from finish import HD_UPLOAD, background, composite, frame
from portrait import portrait
from score import SR, master
from spot import spot
from timeline import FPS, shot

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
ROOT = HERE.parents[1]
OUT = Path("exports")
PLATES = [
    (115, "Lens"),
    (0, "Cover"),
    (125, "Board"),
    (191, "Assembly"),
    (483, "Scan"),
    (544, "Transaction"),
    (803, "Signed"),
    (865, "Power"),
    (910, "Forget"),
    (993, "Colors"),
]


def hd():
    src = OUT / "Goldfish-4K.mp4"
    dest = OUT / "Goldfish-1080p.mp4"
    temp = dest.with_name("." + dest.name)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-y",
            "-threads",
            "4",
            "-i",
            src,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map_metadata",
            "0",
            "-vf",
            "scale=1920:1080:flags=lanczos+accurate_rnd,format=yuv420p",
            "-c:v",
            "libx264",
            "-threads",
            "6",
            "-preset",
            "slow",
            "-crf",
            "16",
            "-g",
            "60",
            *HD_UPLOAD,
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
            "-color_range",
            "tv",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            temp,
        ],
        check=True,
    )
    temp.replace(dest)
    print(dest)


def posters():
    for index, name in PLATES:
        img = Image.fromarray(frame(index, "uhd", 3840))
        dest = OUT / f"Goldfish-{name}.jpg"
        img.save(dest, quality=96, subsampling=0, optimize=True)
        print(dest)
    for index, name in ((0, "Device"), (191, "Parts"), (993, "Cases")):
        t = index / FPS
        scene = shot(t)
        layer = Image.open(f"work/uhd/{index:04}.png").convert("RGBA")
        dest = OUT / f"Goldfish-{name}-Clean.jpg"
        image = composite(background(t, scene, layer.width), layer, scene, t)
        image.save(dest, quality=96, subsampling=0, optimize=True)
        print(dest)


def cover():
    """Render a lightweight copy of the opening frame for the repository."""
    dest = Path("out/Goldfish-Cover.jpg")
    dest.parent.mkdir(exist_ok=True)
    folder = "wide-hd" if Path("work/wide-hd/0000.png").is_file() else "uhd"
    Image.fromarray(frame(0, folder, 1920)).save(dest, quality=95, optimize=True, subsampling=0)
    print(dest)


def vertical():
    img = Image.fromarray(portrait(0, "mobile", 1080))
    img.save(OUT / "Goldfish-Portrait-Cover.jpg", quality=96, subsampling=0, optimize=True)


def social():
    img = Image.fromarray(spot(124))
    img.save(OUT / "Goldfish-On-Purpose-Cover.jpg", quality=96, subsampling=0, optimize=True)


def descriptions():
    for item in Path("descriptions").glob("*.vtt"):
        shutil.copyfile(item, OUT / item.name)


def audio():
    """Deliver 24-bit stems which add back to the exact PCM master."""
    target = OUT / "Goldfish-Audio.zip"
    temp = target.with_name("." + target.name)
    with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=2) as archive:
        for suffix, name, level, seconds in (
            ("", "Widescreen", 1.015, 38),
            ("-portrait", "Portrait", 1.015, 26),
            ("-spot", "On purpose", 1.0, 15),
        ):
            base = f"Goldfish-Audio/{name} {seconds}s/"
            original = Path(f"work/score{suffix}.wav")
            full, hz = sf.read(original, dtype="float64")
            assert hz == SR and full.shape == (seconds * SR, 2)
            music, effects = [
                sf.read(f"work/{track}{suffix}.wav", dtype="float32")[0] for track in ("music", "foley")
            ]
            check, fx = master(music, effects, level, stems=True)
            assert np.max(np.abs(full - check)) <= 2**-23
            fx = np.rint(fx * 2**23) / 2**23
            archive.write(original, base + "Full mix.wav")
            rebuilt = np.zeros_like(full)
            for label, track in (("Effects", fx), ("Music", full - fx)):
                assert np.max(np.abs(track)) < 1
                dest = Path(f"work/{label}{suffix}-stem.wav")
                sf.write(dest, track, SR, subtype="PCM_24")
                rebuilt += sf.read(dest, dtype="float64")[0]
                archive.write(dest, base + label + ".wav")
            assert np.array_equal(rebuilt, full)
            print(name, "sample-exact sum of effects and music", len(full))
        archive.writestr(
            "Goldfish-Audio/Read me.txt",
            "Goldfish   /   Mix and stems   /   48 kHz stereo   /   24-bit PCM\n\n"
            "Use the Full mix alone or line up Music and Effects on two stereo tracks at 0 dB.\n"
            "Start each file at frame zero and mute the video's own audio.\n"
            "The two tracks sum exactly to the uncompressed full mix.\n"
            "The wide and portrait edits use Break. On purpose uses Click.\n"
            "Music generated with ElevenLabs Music v2.5 through BlockRun.\n"
            "These isolated elements are for internal editing only.\n",
        )
    with ZipFile(temp) as archive:
        assert archive.testzip() is None
    temp.replace(target)
    print(target, target.stat().st_size)


def source():
    # A positive list. Never include a local environment, caches or service responses.
    target = OUT / "Goldfish-Source.zip"
    temp = target.with_name("." + target.name)
    items = [
        ROOT / "LICENSE",
        ROOT / "marketing/renders/device.py",
        ROOT / "marketing/renders/assets/word_card.png",
        ROOT / "firmware/sim/samples/mainpsbt_happy_gold_fish_base64.png",
        HERE / "README.md",
        HERE / "out/Goldfish-Cover.jpg",
        HERE / "requirements.txt",
        HERE / "work/music/Break.mp3",
        HERE / "work/music/Click.mp3",
        HERE / "exports/Goldfish-Studio.blend",
        *sorted(HERE.glob("*.py")),
        *sorted(HERE.glob("descriptions/*.vtt")),
        *sorted(HERE.glob("assets/*.png")),
        *sorted(HERE.glob("assets/*.webp")),
        *sorted(HERE.glob("assets/*.svg")),
    ]
    for file in ("Goldfish-HD.blend", "Goldfish-1080p.mp4"):
        release = HERE / "out" / file
        if release.is_file():
            items.append(release)
    fonts = ROOT / "companion/ui/fonts"
    for item in ("rethink-sans-latin-700", "inter-latin-500", "jetbrains-mono-latin-500"):
        items.append(fonts / (item + ".woff2"))
    items.extend(sorted(fonts.glob("LICENSE-*.txt")))
    with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for path in items:
            archive.write(path, Path("Goldfish-Film") / path.relative_to(ROOT))
        archive.write("work/case.stl", "Goldfish-Film/case/exports/case.stl")
        archive.writestr(
            "Goldfish-Film/Start here.txt",
            "Goldfish   /   Less to trust.\n\n"
            "Open marketing/film/exports/Goldfish-Studio.blend for the five 3D scenes.\n"
            "Use marketing/film/README.md to rebuild the motion graphics, mix and edits.\n"
            "For quick text changes, open the separate Goldfish-Edit.zip timeline package.\n"
            "The public demo card must never be used for funds.\n"
            "This private production archive includes the two ElevenLabs music inputs for the edits.\n"
            "For sharing, use the finished videos instead.\n",
        )
    with ZipFile(temp) as archive:
        assert archive.testzip() is None
    temp.replace(target)
    print(target, target.stat().st_size)


if __name__ == "__main__":
    functions = {
        "hd": hd,
        "posters": posters,
        "cover": cover,
        "vertical": vertical,
        "social": social,
        "audio": audio,
        "descriptions": descriptions,
        "source": source,
    }
    p = argparse.ArgumentParser()
    p.add_argument("products", choices=list(functions), nargs="+")
    OUT.mkdir(exist_ok=True)
    for product in p.parse_args().products:
        functions[product]()
