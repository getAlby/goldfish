"""Create the editorial interchange files from the finished Cycles passes."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import soundfile as sf
from PIL import ImageColor

import finish as w
import portrait as v
import spot
from timeline import FPS, ease, out

intro = """Goldfish   /   Less to trust.
Editable video timelines

Unzip this folder before opening Goldfish Edit.blend in Blender 5.1.1.
Keep the Media folder beside the project. The fonts are packed.

Choose a scene in the top bar

01   Less to trust.    38 seconds    1920 × 1080
02   Portrait          26 seconds    1080 × 1920
03   On purpose.       15 seconds    1080 × 1350

Each timeline starts at frame 1. Playback is 30 fps. Press Home over the
timeline to see the full cut, then use the markers to find each beat.

Change a line

Select a text strip above Picture. Edit the Text field in the Strip tab.
If the sidebar is hidden, press N over the timeline. Each line
already has its font, colour, motion and fades. Check both ends of a
longer replacement. Adjacent lines and the device stay where they are.

Recut or remix

The Media folder contains three clean picture files in H.264. They include
the 3D animation, product screens, lighting, particles and brand marks.
The advertising headlines and web address are editable strips. Their
spacing can differ slightly from the final master.

The WAVs start in sync with their picture file. Music and Effects play
together at unity gain for the final mix. Solo either one for a new edit.
The sample rate is 48 kHz. Each file is stereo, 24-bit PCM.

Use Save As to keep a copy of the project. Render Animation writes the
selected scene to the Renders subfolder. To change the actual camera,
case or other geometry, open the separate Goldfish-Studio.blend project.

Source and use

These are internal production assets. Use the finished films for sharing.
The soundtrack was created with ElevenLabs Music v2.5 through BlockRun.
The provider did not identify its underlying license tier.
https://elevenlabs.io/music-terms
https://blockrun.ai/terms

The recovery words and transaction come from the public Goldfish simulator.
Never use the example seed to hold funds.
"""


def plate(name, root, wide, portrait, orbit, scale=1):
    prefix, W, H, N, native = {
        "Wide": ("Widescreen 38s", 1920, 1080, 1140, lambda n, width: w.frame(n, wide, width)),
        "Tall": ("Portrait 26s", 1080, 1920, 780, lambda n, width: v.portrait(n, portrait, width)),
        "Feed": ("On purpose 15s", 1080, 1350, 450, lambda n, width: spot.spot(n, portrait, width, orbit)),
    }[name]
    dest = root / "Media"
    dest.mkdir(parents=True, exist_ok=True)
    file = dest / (name + ".mp4")
    temp = dest / ("." + file.name)
    with ZipFile("exports/Goldfish-Audio.zip") as archive:
        for label in ("Music", "Effects"):
            (dest / f"{name} {label}.wav").write_bytes(archive.read(f"Goldfish-Audio/{prefix}/{label}.wav"))
    titles = {}
    orig = w.label

    def capture(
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
        family=w.TITLE,
        track=-0.035,
        rise=44,
        attack=0.30,
        release=0.16,
    ):
        if t < start or t > end:
            return
        if text == "by":
            return orig(
                dst, text, x, y, size, color, start, end, t, align, family, track, rise, attack, release
            )
        q = out(start, start + attack, t) if attack else 1
        r = ease(end - release, end, t) if release else 0
        op = ease(start, start + attack * 0.72, t) if attack else 1
        opacity = op * (1 - r)
        if opacity <= 0.002:
            return
        pixels, base = w.lettering(text, size, color, family, track)
        # Work in 1080 output pixels independently of the size of the proof.
        s = W / 1920
        tw, th = [max(1, round(z * s / 2)) for z in pixels.size]
        l = round(x * s - {"left": 0, "center": 0.5, "right": 1}[align] * tw)
        u = round((y + rise * (1 - q) - 0.50 * rise * r - base / 2) * s)
        token = (text, start, end)
        title = titles.setdefault(
            token,
            {
                "text": text,
                "face": family,
                "size": round(size * s),
                "width": tw,
                "height": th,
                "rgb": ImageColor.getrgb(color),
                "align": align,
                "poses": [],
            },
        )
        title["poses"].append((round(t * FPS) + 1, l, u, round(opacity, 6)))

    # Both edits resolve label() from their own module. Capture the movement
    # while the original screen, particles and brand marks stay in the picture.
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W // scale}x{H // scale}",
        "-r",
        "30",
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        f"scale={W}:{H}:flags=lanczos+accurate_rnd:out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast" if scale > 1 else "medium",
        "-crf",
        "15" if scale > 1 else "11",
        "-threads",
        "4",
        "-g",
        "15",
        "-bf",
        "0",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        "-metadata",
        "title=Goldfish | " + prefix + " | Clean picture",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    pipe = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    then = time.monotonic()
    w.label = v.label = capture
    try:
        for n in range(N):
            pipe.stdin.write(native(n, W // scale).tobytes())
            if n % 120 == 0:
                print(name, n, "/", N, round(time.monotonic() - then, 2), flush=True)
    finally:
        w.label = v.label = orig
        pipe.stdin.close()
        if pipe.wait() != 0:
            raise RuntimeError("Plate encoding failed")
    for row in titles.values():
        ps = row["poses"]
        assert len(ps) == ps[-1][0] - ps[0][0] + 1, row["text"]
    metadata = {"w": W, "h": H, "frames": N, "labels": list(titles.values()), "name": prefix}
    (root / (name + ".json")).write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
    temp.replace(file)
    print(name, file.stat().st_size, len(titles), "headings", round(time.monotonic() - then, 2), "seconds")


def clean(folder, test=False):
    """ProRes 422 HQ. Keep the animated marks, UI and sync effects and omit music and titles."""
    samples = [0, 115, 125, 191, 483, 544, 803, 865, 910, 993] if test else list(range(1140))
    target = Path("work/test-prores.mov") if test else Path("exports/Goldfish-Clean-4K.mov")
    tmp = target.with_name("." + target.name)
    orig = w.label

    def lockup(dst, text, *a, **kwargs):
        if text == "by":
            orig(dst, text, *a, **kwargs)

    source = Path("work/Effects-stem.wav")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "3840x2160",
        "-r",
        "30",
        "-i",
        "pipe:0",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv422p10le,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited",
        "-c:v",
        "prores_ks",
        "-profile:v",
        "hq",
        "-vendor",
        "apl0",
        "-threads",
        "6",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-c:a",
        "pcm_s24le",
        "-metadata",
        "title=Goldfish | Clean 4K picture and effects",
        "-metadata",
        "artist=Alby",
        "-metadata:s:a:0",
        "handler_name=Goldfish FX",
        "-metadata",
        "comment=Original studio rendering with interface, logos, particles and effects. Advertising copy and music removed.",
        "-t",
        str(len(samples) / 30),
        str(tmp),
    ]
    pipe = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    started = time.monotonic()
    w.label = lockup
    try:
        for index, n in enumerate(samples):
            raw = w.frame(n, folder, 3840)
            pipe.stdin.write(raw.tobytes())
            if index % 60 == 0:
                print(index, len(samples), "elapsed", round(time.monotonic() - started, 2), flush=True)
    finally:
        w.label = orig
        pipe.stdin.close()
        if pipe.wait() != 0:
            raise RuntimeError("ProRes encode failed")
    meta = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", tmp])
    )
    video, audio = meta["streams"]
    assert video["codec_name"] == "prores" and video["profile"] == "HQ" and video["color_space"] == "bt709"
    assert video["width"] == 3840 and video["height"] == 2160 and int(video["nb_frames"]) == len(samples)
    assert audio["codec_name"] == "pcm_s24le" and int(audio["sample_rate"]) == 48000
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-xerror", "-i", tmp, "-vn", "-f", "f32le", "-"]
    )
    pcm = np.frombuffer(raw, "float32").reshape(-1, 2)
    ref = sf.read(source, dtype="float32")[0][: len(samples) * 1600]
    assert np.array_equal(ref, pcm), (len(pcm), len(ref))
    print(
        video["profile"],
        video["pix_fmt"],
        "frames",
        video["nb_frames"],
        "and",
        len(pcm),
        "samples of effects confirmed",
    )
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-threads", "5", "-i", tmp, "-f", "null", "-"], check=True
    )
    tmp.replace(target)
    print(target, round(target.stat().st_size / 1e6, 1), "MB")


def package(root, target):
    """Keep the editor bundle separate from the three-dimensional scene sources."""
    temp = target.with_name("." + target.name)
    paths = [(root / "Goldfish Edit.blend", Path("Goldfish Edit.blend"))]
    for n in ("Wide", "Tall", "Feed"):
        for suffix in (".mp4", " Music.wav", " Effects.wav"):
            relative = Path("Media") / (n + suffix)
            paths.append((root / relative, relative))
    for p in (
        Path("work/rethink-sans-latin-700.ttf"),
        Path("work/inter-latin-500.ttf"),
        Path("../../companion/ui/fonts/LICENSE-Inter.txt"),
        Path("../../companion/ui/fonts/LICENSE-RethinkSans.txt"),
    ):
        paths.append((p, Path("Fonts") / p.name))
    prefix = Path("Goldfish Edit")
    with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=2) as out:
        out.writestr(str(prefix / "Start here.txt"), intro)
        for source, dest in paths:
            out.write(source, prefix / dest)
    with ZipFile(temp) as z:
        assert len(z.infolist()) == 15
        assert z.testzip() is None
    temp.replace(target)
    print(target, target.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["create", "assemble", "clean"])
    p.add_argument("--root", type=Path)
    p.add_argument("--wide", default="uhd")
    p.add_argument("--portrait", default="mobile")
    p.add_argument("--orbit", default="orbit")
    p.add_argument(
        "--test",
        action="store_true",
        help="Use smaller source pictures for a draft edit, or ten frames for the ProRes encoding test.",
    )
    a = p.parse_args()
    a.root = a.root or Path("work/edit-test" if a.test else "work/edit")
    Path("exports").mkdir(exist_ok=True)
    if a.action == "clean":
        clean(a.wide, a.test)
    else:
        if a.action == "create":
            for key in ("Wide", "Tall", "Feed"):
                plate(key, a.root, a.wide, a.portrait, a.orbit, 3 if a.test else 1)
        subprocess.run([sys.executable, "build_edit.py", str(a.root)], check=True)
        package(a.root, a.root / "Edit-test.zip" if a.test else Path("exports/Goldfish-Edit.zip"))
