"""A continuous eight-second product shot that repeats without a cut."""

import argparse
import itertools
import math
import time
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

from hardware import dock
from stage import (
    HERE,
    Orange,
    Vector,
    bpy,
    cam,
    cam_data,
    device,
    light,
    product_rotation,
    scene,
    screen_bsdf,
    setup,
    studio,
)
from studio import set_interpolation, write_project
from timeline import FPS, ease, ease5, ramp

PERIOD = 8
N = PERIOD * FPS
parser = argparse.ArgumentParser()
parser.add_argument("--width", type=int, default=1440)
parser.add_argument("--samples", type=int, default=24)
parser.add_argument("--folder", default="orbit")
parser.add_argument("--step", type=int, default=1)
parser.add_argument("--cpu", action="store_true")
parser.add_argument("--force", action="store_true")
parser.add_argument("--blend", type=Path)
args = parser.parse_args()

directory = HERE / "work" / args.folder
directory.mkdir(exist_ok=True, parents=True)
world = setup(args.width, args.samples, not args.cpu, True)
scene.render.resolution_y = args.width
scene.render.motion_blur_shutter = 0.46
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.136
lights = studio()
for l, a in zip(lights, [0.286, 0.43, 0.48, 0.44, 0.47, 0.108]):
    l.data.energy *= a
rim = light("Moving ribbon", (-4.0, 2.0, -3.85), (0.36, 6.1), 41, (0.63, 0.90, 1))
lens = 79
cam_data.lens = lens
cam_data.dof.aperture_fstop = 1.46
hero, shell, board, eye, plug = device("Goldfish", Orange, True, True)
hero.rotation_mode = "QUATERNION"
# Position, axial tilt, turn, roll, breathing room and vertical centre.
# Solve a periodic path in a rotating coordinate system so position and
# velocity match at the cut from frame 239 back to 0.
points = np.array(
    [
        [0, -11, -27, -10, 0.805, 0.485],
        [0.56, -16, -12, -12, 0.809, 0.475],
        [1.32, -40, 16, -22, 0.822, 0.484],
        [1.99, -13, 69, -14, 0.780, 0.491],
        [2.77, 7, 111, 14, 0.841, 0.512],
        [3.48, 9, 124, 8, 0.843, 0.51],
        [4.1, 10, 135, -4, 0.816, 0.503],
        [4.92, 7, 162, -17, 0.799, 0.499],
        [5.66, -1, 185, -8, 0.845, 0.501],
        [6.14, -8, 214, 7, 0.79, 0.507],
        [6.87, -22, 291, 17, 0.791, 0.49],
        [7.40, -15, 315, 0, 0.812, 0.484],
        [8, -11, 333, -10, 0.805, 0.485],
    ],
    float,
)
points[:, 2] -= points[:, 0] * 360 / PERIOD
path = CubicSpline(points[:, 0], points[:, 1:], bc_type="periodic")


def geometry(t):
    x, y, z, occupancy, cy = path(t % PERIOD)
    y += t * 360 / PERIOD
    rot = product_rotation(x, y, z)
    released = ease5(1.84, 2.95, t) * (1 - ease5(3.92, 4.91, t))
    board_z = 4.16 * released
    case_z = -4.43 * released
    module = ease5(2.21, 3.15, t) * (1 - ease5(3.58, 4.46, t))
    eye_z = board_z * (1 - module)
    unplug = ease5(0.71, 1.66, t) * (1 - ease5(6.59, 7.46, t))
    return rot, case_z, board_z, eye_z, unplug, occupancy, cy


def geometry_bounds(i):
    rot, case_z, board_z, eye_z, _, occupancy, cy = geometry(i / FPS)
    bounds = []
    for z, lo, hi in [(case_z, -0.9, 0.79), (board_z, -0.70, 0.90)]:
        bounds.extend(
            rot @ Vector(p) for p in itertools.product((-1.855, 1.855), (-2.935, 2.935), (z + lo, z + hi))
        )
    bounds.extend(
        rot @ Vector(p)
        for p in itertools.product((-0.63, 0.63), (-0.81, 0.91), (eye_z - 0.64, eye_z + 0.06))
    )
    xyz = np.array(bounds)
    projected = xyz[:, :2]
    # Account for perspective difference between the layers of the board.
    for _ in range(4):
        width = np.max(np.ptp(projected, axis=0)) / occupancy
        depth = width * lens / 36.0
        projected = xyz[:, :2] / (1.0 - xyz[:, 2:] / depth)
    pos = -(np.max(projected, axis=0) + np.min(projected, axis=0)) / 2
    pos[1] += (0.5 - cy) * width
    return width, pos[0], pos[1]


bounds = gaussian_filter1d(np.array([geometry_bounds(f) for f in range(N)]), 4.8, axis=0, mode="wrap")
prior = None
for f in range(-1, N + 2):
    t = f / FPS
    rot, case_z, board_z, eye_z, unplug, occupancy, cy = geometry(t)
    width, x, y = bounds[f % N]
    hero.location = (x, y, 0)
    q = rot.to_quaternion()
    if prior and prior.dot(q) < 0:
        q.negate()
    prior = q
    hero.rotation_quaternion = q
    hero.keyframe_insert("rotation_quaternion", frame=f)
    shell.location.z = case_z
    board.location.z = board_z
    eye.location.z = eye_z
    dock(f, eye, 1 - ramp(1.986, 2.59, t) + ramp(4.085, 4.79, t))
    plug.location.y = -12.0 * unplug
    cam.location.z = width * lens / 36
    cam_data.dof.focus_distance = (
        cam.location.z - 0.79 + 0.56 * ease(1.34, 2.33, t) - 0.56 * ease(6.0, 7.53, t)
    )
    cam_data.dof.keyframe_insert("focus_distance", frame=f)
    phase = 2 * math.pi * t / PERIOD
    rim.location = (4.8 * math.sin(phase), 1.3 + 2.6 * math.cos(phase), -4.3)
    rim.rotation_euler = (-rim.location).to_track_quat("-Z", "Y").to_euler()
    rim.keyframe_insert("rotation_euler", frame=f)
    rim.data.energy = 19 + 49 * ease(3.88, 5.63, t) * (1 - ease(5.65, 6.7, t))
    rim.data.keyframe_insert("energy", frame=f)
    for o in (hero, shell, board, eye, plug, cam, rim):
        o.keyframe_insert("location", frame=f)
    if f in (-1, 0, 26, 228, N):
        screen_bsdf.inputs["Emission Strength"].default_value = 0.94 if f < 26 or f >= 228 else 0
        screen_bsdf.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)

set_interpolation(screen_bsdf.id_data.animation_data.action, "CONSTANT")
if args.blend:
    for marker, f in [
        ("Powered", 0),
        ("Disconnect", 26),
        ("Separate", 63),
        ("Camera", 99),
        ("Close", 130),
        ("Rear", 164),
        ("Power on", 228),
    ]:
        scene.timeline_markers.new(marker, frame=f)
    write_project(scene, args.blend, "05  Continuous orbit", 0, N - 1, 102)
    raise SystemExit(0)

start = time.monotonic()
for f in range(0, N, args.step):
    destination = directory / f"{f:04}.png"
    if destination.exists() and not args.force:
        continue
    scene.frame_set(f)
    tmp = directory / ("." + destination.name)
    scene.render.filepath = str(tmp)
    before = time.monotonic()
    bpy.ops.render.render(write_still=True)
    tmp.replace(destination)
    print(
        "Frame",
        f,
        "took",
        round(time.monotonic() - before, 2),
        "elapsed",
        round(time.monotonic() - start, 1),
        flush=True,
    )
