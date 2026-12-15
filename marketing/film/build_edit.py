"""Portable native text and sound timelines. Each clean picture already contains the Cycles render."""

import json
import os
import sys
from pathlib import Path

import bpy
from PIL import Image

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else BASE / "work/edit"
stages = [
    ("Wide", "01   Less to trust    •    16x9"),
    ("Tall", "02   Portrait    •    9x16"),
    ("Feed", "03   On purpose    •    4x5"),
]
if len(sys.argv) > 2:
    stages = [(name, title) for name, title in stages if name in sys.argv[2:]]
cues = {
    "Wide": [
        (0, "Less to trust"),
        (120, "Board"),
        (165, "Assembly"),
        (255, "Profile"),
        (315, "Roll the dice"),
        (390, "Scan the backup"),
        (525, "Transaction QR"),
        (600, "Review"),
        (705, "Slide to sign"),
        (765, "Signed QR"),
        (840, "Unplug"),
        (859, "Power out"),
        (945, "Open source"),
        (1035, "Goldfish"),
    ],
    "Tall": [
        (0, "Less to trust"),
        (120, "Assembly"),
        (210, "Scan the backup"),
        (315, "Transaction QR"),
        (390, "Review"),
        (450, "Slide to sign"),
        (510, "Signed QR"),
        (570, "Unplug"),
        (589, "Power out"),
        (675, "Goldfish"),
    ],
    "Feed": [
        (0, "The memory of a goldfish"),
        (135, "Review"),
        (195, "Slide to sign"),
        (225, "Signed QR"),
        (285, "Unplug"),
        (304, "Power out"),
        (375, "On purpose"),
    ],
}
bpy.ops.wm.read_factory_settings(app_template="Video_Editing")
bpy.context.preferences.filepaths.save_version = 0
# Keep the internal strip directories relative when Blender stores the project.
os.chdir(ROOT)
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == "FILE_BROWSER" and space.params:
                # The saved project includes the full directory buffer after its terminator.
                space.params.directory = b"/" * len(space.params.directory)
                space.params.directory = b"//"
window = bpy.context.window
fonts = {}


def face(key):
    if key not in fonts:
        face = bpy.data.fonts.load(str(BASE / "work" / f"{key}.ttf"))
        face.pack()
        face.filepath = "/" * len(face.filepath.encode())
        face.filepath = "//Fonts/" + key + ".ttf"
        fonts[key] = face
    return fonts[key]


def config(scene, meta):
    r = scene.render
    r.resolution_x = meta["w"]
    r.resolution_y = meta["h"]
    r.resolution_percentage = 100
    r.fps = 30
    r.fps_base = 1
    r.pixel_aspect_x = 1
    r.pixel_aspect_y = 1
    r.threads_mode = "FIXED"
    r.threads = 3
    r.use_sequencer = True
    r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.film_transparent = True
    r.image_settings.color_mode = "RGBA"
    r.image_settings.compression = 8
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.sequencer_colorspace_settings.name = "sRGB"
    scene.frame_start = 1
    scene.frame_end = meta["frames"]
    ed = scene.sequence_editor_create()
    return ed


def typeset(s, row):
    s.font = face(row["face"])
    s.font_size = row["size"]
    s.text = row["text"]
    # Reference frame for measuring each title in Blender's own font rasteriser.
    align = row["align"]
    s.anchor_x = align.upper()
    s.anchor_y = "CENTER"
    s.location = ({"center": 0.5, "left": 0.03, "right": 0.97}[align], 0.5)
    s.wrap_width = 0
    s.color = tuple(v / 255 for v in row["rgb"]) + (1,)
    s.blend_type = "ALPHA_OVER"
    s.transform.filter = "CUBIC_MITCHELL"
    s.transform.origin = s.location
    s.use_shadow = False


def calibrate(meta, filename):
    """Fit each native text strip to the exact bounds of the tracked film typography."""
    scene = bpy.data.scenes.new("Measure")
    ed = config(scene, meta)
    window.scene = scene
    for i, row in enumerate(meta["labels"]):
        s = ed.strips.new_effect(name=row["text"], type="TEXT", channel=1, frame_start=i + 1, length=1)
        typeset(s, row)
    marks = []
    for i, row in enumerate(meta["labels"]):
        scene.frame_set(i + 1)
        scene.render.filepath = str(filename)
        bpy.ops.render.render(write_still=True, scene=scene.name)
        with Image.open(filename) as im:
            left, top, right, bottom = im.getchannel("A").point(lambda x: 255 if x > 40 else 0).getbbox()
        assert left > 0 and top > 0 and right < meta["w"] and bottom < meta["h"], (
            left,
            top,
            right,
            bottom,
            row,
        )
        sx = row["width"] / (right - left)
        sy = row["height"] / (bottom - top)
        # Measure the actual scaled result. Blender strip origins account for transparent canvas bounds.
        current = next(s for s in ed.strips if s.frame_start == i + 1)
        current.transform.scale_x = sx
        current.transform.scale_y = sy
        bpy.ops.render.render(write_still=True, scene=scene.name)
        with Image.open(filename) as im:
            posx, posy, right, bottom = im.getchannel("A").point(lambda x: 255 if x > 40 else 0).getbbox()
        assert abs(right - posx - row["width"]) <= 3 and abs(bottom - posy - row["height"]) <= 3, (
            row["text"],
            right - posx,
            bottom - posy,
            row["width"],
            row["height"],
        )
        print("Text", row["text"], round(sx, 4), round(sy, 4), row["poses"][0][0], row["poses"][-1][0])
        assert 0.70 < sx < 1.18 and 0.80 < sy < 1.18, (row["text"], sx, sy)
        marks.append((sx, sy, posx, posy))
    return marks, scene


def sparse(series):
    """Keep both ends of a hold. Drop the redundant keys between them."""
    for i, vector in enumerate(series):
        if i and i + 1 < len(series) and series[i - 1][1:] == vector[1:] == series[i + 1][1:]:
            continue
        yield vector


def make(meta, name, base, cal):
    ed = config(base, meta)
    window.scene = base
    base.use_fake_user = True
    media = Path("Media")
    pic = ed.strips.new_movie(
        "Picture     /     " + meta["name"], str(media / (name + ".mp4")), channel=3, frame_start=1
    )
    assert pic.content_duration == meta["frames"], (pic.content_duration, meta["frames"])
    pic.color_tag = "COLOR_05"
    pic.blend_type = "REPLACE"
    # Keep the picture as one continuous track. Split at markers to lift a single shot.
    tracks = meta.get("tracks", ["Music", "Effects"])
    for index, title in enumerate(tracks):
        audio = ed.strips.new_sound(
            title + "     /     " + meta["name"],
            str(media / (name + " " + title + ".wav")),
            channel=index + 1,
            frame_start=1,
        )
        audio.show_waveform = True
        audio.volume = 1.0
        audio.color_tag = ("COLOR_03", "COLOR_04")[index]
        assert audio.content_duration == meta["frames"], audio.content_duration
    free = [0] * 4
    for num, (row, (sx, sy, px, py)) in enumerate(zip(meta["labels"], cal)):
        poses = row["poses"]
        start = poses[0][0]
        end = poses[-1][0] + 1
        i = next(i for i, old in enumerate(free) if old <= start)
        free[i] = end
        s = ed.strips.new_effect(
            name=f"{num + 1:02d}   " + row["text"],
            type="TEXT",
            channel=i + 4,
            frame_start=start,
            length=end - start,
        )
        typeset(s, row)
        s.color_tag = "COLOR_02" if row["rgb"][0] > row["rgb"][2] + 100 else "COLOR_06"
        s.transform.scale_x = sx
        s.transform.scale_y = sy
        for f, x, y, alpha in sparse(poses):
            s.transform.offset_x = x - px
            s.transform.offset_y = py - y
            s.blend_alpha = alpha
            s.transform.keyframe_insert("offset_x", frame=f)
            s.transform.keyframe_insert("offset_y", frame=f)
            s.keyframe_insert("blend_alpha", frame=f)
    for j, caption in enumerate(
        [*tracks, *([""] * (2 - len(tracks))), "Picture", "Titles 1", "Titles 2", "Titles 3", "Titles 4"]
    ):
        if caption:
            ed.channels[j + 1].name = caption
    for n, title in cues[name]:
        base.timeline_markers.new(title, frame=n + 1)
    for s in ed.strips:
        s.select = False
    ed.active_strip = next(s for s in ed.strips if s.type == "TEXT")
    ed.active_strip.select = True
    r = base.render
    r.threads_mode = "AUTO"
    r.film_transparent = False
    r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.audio_codec = "AAC"
    r.ffmpeg.audio_mixrate = 48000
    r.ffmpeg.audio_bitrate = 256
    r.ffmpeg.audio_channels = "STEREO"
    r.ffmpeg.constant_rate_factor = "CUSTOM"
    r.ffmpeg.custom_constant_rate_factor = 15
    r.ffmpeg.gopsize = 30
    r.filepath = "//Renders/Goldfish-" + name + "-"
    base.frame_set(1)
    print("READY", base.name, len(ed.strips))
    return base


scenes = []
for name, title in stages:
    assert (ROOT / (name + ".json")).is_file(), (
        "Run edit_media.py create for the selected picture tracks first."
    )
    meta = json.loads((ROOT / (name + ".json")).read_text())
    scene = bpy.context.scene if not scenes else bpy.data.scenes.new(title)
    scene.name = title
    marks, calibration = calibrate(meta, ROOT / "calibration.png")
    scenes.append(make(meta, name, scene, marks))
    bpy.data.scenes.remove(calibration)
# Sparse strips need straight interpolation to preserve the resting poses.
for act in bpy.data.actions:
    for layer in act.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for kp in curve.keyframe_points:
                        kp.interpolation = "LINEAR"
window.scene = scenes[0]
for area in bpy.context.screen.areas:
    if area.type == "SEQUENCE_EDITOR" and area.spaces.active.view_type == "SEQUENCER":
        area.spaces.active.show_region_ui = True
print("Workspace ready")
for s in bpy.data.sounds:
    s.filepath = "//Media/" + Path(s.filepath).name
for sc in scenes:
    for strip in sc.sequence_editor.strips:
        if strip.type == "MOVIE":
            strip.filepath = "//Media/" + Path(strip.filepath).name
memo = bpy.data.texts.new("Editing Goldfish")
memo.write("""Goldfish   /   Less to trust.

Use the timeline markers to jump between shots.
Select a title in the timeline and edit the Text field in the Strip tab.
If the sidebar is hidden, press N over the timeline.
Its timing, movement, colour and font are already set.
The picture includes the 3D motion, light, logo and particles.
All audio tracks start at frame one.
Use Render Animation to write a new cut to Renders. Keep the Media folder beside this file.
These timelines use the public simulator. Never use the demo words with funds.
The audio is included only for editing the Goldfish films.
""")
memo.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "Goldfish Edit.blend"), compress=True, relative_remap=False)
