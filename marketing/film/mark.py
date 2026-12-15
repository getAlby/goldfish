"""Separate Cycles pass for the dimensional closing mark. Source rectangles come from the official SVG."""

import argparse
import random
import xml.etree.ElementTree as ET
from math import pi, sin
from pathlib import Path

from stage import (
    HERE,
    Vector,
    box,
    bpy,
    cam,
    cam_data,
    group,
    scene,
    setup,
    studio,
    surface,
)
from timeline import ease5

p = argparse.ArgumentParser()
p.add_argument("--width", type=int, default=960)
p.add_argument("--samples", type=int, default=8)
p.add_argument("--folder", default="proxy")
p.add_argument("--step", type=int, default=1)
p.add_argument("--cpu", action="store_true")
p.add_argument("--portrait", action="store_true")
p.add_argument("--blend", type=Path)
p.add_argument("--force", action="store_true")
args = p.parse_args()
outdir = HERE / "work" / (args.folder + "-logo")
outdir.mkdir(parents=True, exist_ok=True)
setup(args.width, args.samples, not args.cpu, True)
cam_data.lens = 64
cam.location = (0, 0, 19.2 * 64 / 36)
origin = 1.19
if args.portrait:
    scene.render.resolution_y = args.width * 16 // 9
    cam_data.sensor_fit = "VERTICAL"
    cam_data.sensor_height = 36
    units = 10.05 / 838
    cam.location.z = 1920 * units * 64 / 36
    origin = (960 - 772) * units
cam_data.dof.focus_distance = cam.location.z
cam_data.dof.aperture_fstop = 0.74
scene.render.motion_blur_shutter = 0.255
for lamp, k in zip(studio(), [0.44, 0.26, 0.56, 0.27, 0.39, 0.19]):
    lamp.data.energy *= k
face = surface("Orange", (1, 0.176, 0.021), 0.26, 0.05, 0.16)
ink = surface("Finder", (0.007, 0.017, 0.024), 0.34, 0.09)
paper = surface("Eye white", (0.94, 0.94, 0.94), 0.41)
objects = []
lockup = ET.parse("assets/lockup.svg").getroot()
scale = 10.05 / 293.26
eye = None
for i, r in enumerate(list(lockup)[:-1]):
    x, y, w, h, rx = [float(r.get(attr)) for attr in ["x", "y", "width", "height", "rx"]]
    final = Vector(((x + w / 2 + 2 - 293.26 / 2) * scale, origin - (y + h / 2 + 2 - 58.62 / 2) * scale, 0))
    if i < 22:
        parent = group("Logo module" if i < 21 else "Finder")
        objects.append((parent, final))
        if i == 21:
            eye = parent
    else:
        parent = eye
    depth = 0.275 if i < 21 else [0.34, 0.026, 0.038][i - 21]
    z = {22: 0.019, 23: 0.049}.get(i, 0)
    material = face if i < 21 else (paper if i == 22 else ink)
    box(
        "Enamel",
        (w * scale, h * scale, depth),
        (0, 0, z - depth / 2),
        material,
        parent,
        rx * scale,
        min(0.022, depth / 3),
    )
for i, (module, end) in enumerate(objects):
    rnd = random.Random(878 + i)
    entry = 33.748 + rnd.random() * 0.31
    target = 35.16 + 0.31 * ((end.x + 5) / 3) + rnd.uniform(-0.05, 0.05)
    if i == 21:
        target = 35.20
    start = Vector((rnd.uniform(-2.2, 5.3), -6.3 - rnd.random() * 2, 15 + rnd.random() * 10))
    if i == 21:
        start = Vector((4.75, -6.8, 13.2))
    bow = Vector((rnd.uniform(-6, 3), rnd.uniform(0.8, 6.1), rnd.uniform(-2, 3)))
    if i == 21:
        bow = Vector((-1.4, 4.2, -2.8))
    if args.portrait:
        start.y *= 1.83
        start.x *= 0.76
        bow.x *= 0.61
        entry += 0.29
    spins = Vector(
        (rnd.uniform(-1.3, 1.3) * pi, rnd.uniform(-1.55, 1.55) * pi, rnd.uniform(-0.6, 0.6) * pi)
    )
    if i == 21:
        spins = Vector((pi * 0.54, pi * 1.24, pi * 0.21))
    for n in range(1019, 1070):
        v = ease5(entry, target, n / 30)
        module.location = start.lerp(end, v) + bow * sin(pi * v)
        module.rotation_euler = tuple(spins * (1 - v))
        module.keyframe_insert("location", frame=n)
        module.keyframe_insert("rotation_euler", frame=n)
if args.blend:
    from studio import write_project

    name = "04  Portrait logo" if args.portrait else "02  Widescreen logo"
    write_project(scene, args.blend, name, 1035 if args.portrait else 1020, 1068, 1051)
    raise SystemExit(0)

for n in range(1020, 1069, args.step):
    if args.portrait and n < 1035:
        continue
    frame_id = n - 360 if args.portrait else n
    dest = outdir / f"{frame_id:04}.png"
    if dest.exists() and not args.force:
        continue
    scene.frame_set(n)
    scene.render.filepath = str(outdir / ("." + dest.name))
    bpy.ops.render.render(write_still=True)
    Path(scene.render.filepath).replace(dest)
