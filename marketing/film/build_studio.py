"""Pack the animated product and logo in a self-contained Blender file."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--hd", action="store_true", help="Pack only the two launch film scenes.")
hd = parser.parse_args().hd

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
intermediate = HERE / "work/studio"
intermediate.mkdir(exist_ok=True, parents=True)
target = HERE / "exports" / ("Goldfish-HD.blend" if hd else "Goldfish-Studio.blend")
target.parent.mkdir(exist_ok=True)
scenes = []
passes = (
    ("wide", "shoot"),
    ("wide-mark", "mark"),
    ("portrait", "shoot"),
    ("portrait-mark", "mark"),
    ("orbit", "orbit"),
)
for name, source in passes[:2] if hd else passes:
    portrait = name.startswith("portrait")
    file = intermediate / (name + ".blend")
    args = [
        sys.executable,
        source + ".py",
        "--width",
        "1080" if portrait else ("1440" if source == "orbit" else "1920"),
        "--samples",
        "24" if portrait or source == "orbit" else "18",
        "--blend",
        file,
    ]
    if portrait:
        args.append("--portrait")
    subprocess.run(args, check=True)
    scenes.append(file)

bpy.ops.wm.open_mainfile(filepath=str(scenes[0]))
for source in scenes[1:]:
    with bpy.data.libraries.load(str(source), link=False, relative=True) as (available, loaded):
        loaded.scenes = available.scenes
assert len(bpy.data.scenes) == len(scenes)
for im in bpy.data.images:
    if im.source == "FILE" and im.users:
        assert im.packed_file, im.name
for sc in bpy.data.scenes:
    sc.use_fake_user = True
    print(
        sc.name,
        sc.frame_start,
        sc.frame_end,
        sc.render.resolution_x,
        sc.render.resolution_y,
        len(sc.objects),
    )
bpy.context.window.scene = bpy.data.scenes["01  Widescreen"]
bpy.context.window.scene.frame_set(0)
notes = bpy.data.texts.new("About this studio")
notes.write("""Goldfish   /   Less to trust.

Choose a scene in the top bar. Use the timeline markers to visit a shot.

01   Widescreen     0–1034    1920 × 1080
02   Wide logo      1020–1068 1920 × 1080
""")
if not hd:
    notes.write("""03   Portrait       0–674     1080 × 1920
04   Portrait logo  1035–1068 1080 × 1920
05   Orbit          0–239     1440 × 1440

The portrait logo's source frame 1035 lands at frame 675 in its edit.
""")
notes.write("""
Every camera, light, mesh and image here runs locally without Python drivers.
The LCD switches real simulator captures through an animated UV atlas.
A single scene unit is 10 mm. The assembled case measures 37.1 × 58.7 × 18 mm.
The internal components are visual approximations for animation.

The PNG passes have transparent backgrounds. Put the device frames in
work/wide-hd/ and logo frames in work/wide-hd-logo/ under marketing/film.
Use finish.py to composite the backgrounds, titles, particles and music.
For the complete soundtrack, use --audio out/Goldfish-1080p.mp4.
The music was made with ElevenLabs Music v2.5.

The recovery words, coin and signatures are public examples for demonstration.
Do not use the example seed to hold funds.
""")
notes.use_fake_user = True
# Open the Shading workspace's file browser beside the project on any machine.
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == "FILE_BROWSER" and space.params:
                # Blender serializes the whole directory buffer, including bytes after its terminator.
                space.params.directory = b"/" * len(space.params.directory)
                space.params.directory = b"//"

bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True, relative_remap=False)
