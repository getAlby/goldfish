"""Blender/Cycles render pass. Animate the hardware itself, including the cards, cable and optics."""

import argparse
import sys
import time
from math import acos, atan2, degrees, pi, sin
from pathlib import Path

from hardware import dock
from panel import aperture
from stage import (
    HERE,
    Black,
    Blue,
    Orange,
    Pearl,
    Vector,
    bpy,
    cam,
    cam_data,
    device,
    display,
    light,
    product_rotation,
    prop_card,
    prop_die,
    qr_prop,
    scene,
    screen_bsdf,
    screen_tex,
    setup,
    studio,
)
from timeline import (
    BEAUTY_END,
    CUTS,
    FPS,
    PORTRAIT_END,
    ease,
    ease5,
    linear,
    mix,
    out,
    portrait_shot,
    ramp,
    shot,
    source_time,
)

p = argparse.ArgumentParser()
p.add_argument("--width", type=int, default=960)
p.add_argument("--samples", type=int, default=8)
p.add_argument("--folder", default="proof")
p.add_argument("--frames", type=str, default="all")
p.add_argument("--step", type=int, default=1)
p.add_argument("--portrait", action="store_true")
p.add_argument("--cpu", action="store_true")
p.add_argument("--still", action="store_true")
p.add_argument("--force", action="store_true")
p.add_argument("--save", action="store_true")
p.add_argument("--blend", type=Path)
args = p.parse_args()
folder = HERE / "work" / args.folder
folder.mkdir(parents=True, exist_ok=True)
frame_limit = PORTRAIT_END if args.portrait else BEAUTY_END
get_shot = portrait_shot if args.portrait else shot
if args.frames == "all":
    frames = list(range(0, frame_limit, args.step))
else:
    frames = []
    for group_ in args.frames.split(","):
        if "-" in group_:
            start, end = map(int, group_.split("-"))
            frames += list(range(start, end + 1, args.step))
        else:
            frames.append(int(group_))
frames = [
    f for f in frames if 0 <= f < frame_limit and (args.force or not (folder / f"{f:04d}.png").exists())
]
if not frames and not args.blend:
    sys.exit(0)
world = setup(args.width, args.samples, not args.cpu, not args.still)
gate = (1, 9 / 16)
if args.portrait:
    gate = (9 / 16, 1)
    scene.render.resolution_y = args.width * 16 // 9
    cam_data.sensor_fit = "VERTICAL"
    cam_data.sensor_height = 36
lights = studio()
power = [o.data.energy for o in lights]
glint = light("Travelling catchlight", (-3, 1.3, 4), (0.205, 3.8), 0, (0.58, 0.81, 1))
hero, shell, board, eye, plug = device("Goldfish", Orange, True, True)
die = prop_die()
paper = prop_card()
qr = qr_prop()
variants = [
    device(name, material, False, False, False)[0]
    for name, material in [("Bone", Pearl), ("Graphite", Black), ("Lagoon", Blue)]
]
objects = [hero, shell, board, eye, plug, die, paper, qr, *variants, cam]
for ob in objects:
    ob.rotation_mode = "QUATERNION"


def pose(ob, at=(0, 0, 0), angles=(0, 0, 0)):
    ob.rotation_quaternion = product_rotation(*angles).to_quaternion()
    ob.location = at


def look(w, lens=77, aperture=0.91):
    global width, depth
    width = w
    depth = w * lens / 36
    cam.location = (0, 0, depth)
    cam_data.lens = lens
    cam_data.dof.aperture_fstop = aperture
    cam_data.dof.focus_distance = depth


def framed(obj, xy, rotation, anchor=(0, 0, 0), z=0, focus=True):
    # Solve the camera projection at a point on the moving model.
    pose(obj, angles=rotation)
    offset = obj.rotation_quaternion @ Vector(anchor)
    scale = width * (depth - z - offset.z) / depth
    obj.location = (
        scale * (xy[0] - 0.5) * gate[0] - offset.x,
        scale * (0.5 - xy[1]) * gate[1] - offset.y,
        z,
    )
    if focus:
        cam_data.dof.focus_distance = depth - z - offset.z


def target(obj, anchor):
    cam_data.dof.focus_distance = depth - obj.location.z - (obj.rotation_quaternion @ Vector(anchor)).z


def signed(t):
    # The normal-density animated QR in ui.cpp alternates 350 and 250 ms.
    elapsed = round((t - 25.5) * 1000)
    n = 0
    boundary = 300
    while elapsed >= boundary and n < 11:
        n += 1
        boundary += 350 if n % 2 else 250
    return f"signed{n:02}"


def opening(t, vertical):
    """Start on the lit signer, rotate past its profile and push into the camera glass."""
    turn = ease5(2.06, 3.32, t)
    glide = ease(0, 2.63, t)
    travel = linear((t - 3.13) / 1.32)
    push = ease5(2.63, 3.60, t)
    tilt = mix(-12 + 15 * glide, 16 - 18 * travel, turn)
    heading = mix(-34 + 32 * glide, -164 - 26 * travel, turn)
    roll = mix(-9 + 12 * glide, 35 - 50 * travel, turn)
    if vertical:
        far = 11.25 + 0.53 * glide
        near = 1.42 + 0.59 * travel
        xy = (
            mix(0.50 + 0.035 * sin(1.55 * t), 0.552 - 0.122 * travel, turn),
            mix(0.575, 0.488 + 0.04 * travel, turn),
        )
        aperture = mix(1.19, 0.61, push)
        lens = mix(78, 92, push)
    else:
        far = 13.78 + 0.52 * glide
        near = 1.49 + 0.58 * travel
        xy = (
            mix(0.738, 0.56 - 0.151 * travel, turn),
            mix(0.498 - 0.015 * sin(1.55 * t), 0.48 + 0.096 * travel, turn),
        )
        aperture = mix(1.17, 0.59, push)
        lens = mix(80, 92, push)
    look(far * (near / far) ** push, lens, aperture)
    framed(hero, xy, (tilt, heading, roll), (0, 0.48 * push, -0.602 * push))
    target(hero, (0, mix(0.15, 0.48, turn), mix(0.90, -0.602, turn)))
    plug.location.y = 0


def tabletop(t):
    """One continuous camera move. The die clears the set as the backup arrives behind the signer."""
    dice_t = max(0, t - 10.50)
    v = linear(dice_t / 2.5)
    move = out(0, 0.90, dice_t)
    swap = ease5(12.40, 14.31, t)
    read = linear((t - 14) / 3.50)
    near = ease(14.86, 17.80, t)
    look(12.8 + 1.06 * move - 1.30 * v + 4.57 * swap - 4.9 * near, 79 - 4 * swap, 1.16 + 0.26 * swap)
    slip = sin(pi * swap)
    angle = (
        -15 + 11 * move - 8 * swap + 8 * read,
        40 - 27 * move - 24 * swap + 8 * read - 34 * slip,
        15 - 11 * move - 12 * swap + 5 * read - 7 * slip,
    )
    framed(
        hero,
        (
            0.236 + 0.025 * move + 0.025 * v + 0.485 * swap - 0.076 * read,
            0.55 - 0.058 * move + 0.047 * swap - 0.035 * read - 0.041 * slip,
        ),
        angle,
        anchor=(0, 0, 0.2 * (1 - swap)),
        z=0.78 * slip,
    )
    target(hero, (0, 0.15, 0.9))
    plug.location.y = 0
    exit_die = ease5(12.39, 13.15, t)
    toss = out(0, 1.9, dice_t)
    framed(
        die,
        (
            0.677 + 0.051 * toss + 0.63 * exit_die,
            0.89 - 0.157 * toss - 0.075 * sin(pi * v) + 0.29 * exit_die,
        ),
        (
            66 + 261 * toss + 15 * v + 116 * exit_die,
            130 + 275 * toss + 17 * v + 132 * exit_die,
            270 - 245 * toss + 7 * v - 184 * exit_die,
        ),
        z=2.3 - 0.90 * v,
        focus=False,
    )
    paper_in = ease5(12.59, 14.29, t)
    framed(
        paper,
        (0.286 - 0.092 * read - 0.70 * (1 - paper_in), 0.659 + 0.099 * read + 0.15 * (1 - paper_in)),
        (
            -19 + 19 * read - 22 * (1 - paper_in),
            16 - 26 * read + 19 * (1 - paper_in),
            7 - 13 * read - 35 * (1 - paper_in),
        ),
        z=-2.25,
        focus=False,
    )
    if t < 11.28:
        return "15_new_seed"
    if t < 13.31:
        return "16_dice"
    k = t - 14
    n = round(
        14 * out(0, 0.53, k) + 32 * ramp(0.54, 1.30, k) + 4 * ramp(1.30, 1.54, k) + 9 * ramp(1.78, 2.42, k)
    )
    if k >= 2.49:
        n = 61
    return f"word{n:02}" if k < 2.96 else "3_seed_loaded"


def transaction(t, vertical):
    """Aim the rear optical axis at the transaction, then swing to the review screen."""
    local = t - CUTS[8]
    v = linear(local / 2.50)
    reveal = ease5(1.36, 2.50, local)
    approach = 1 - ease5(-0.02, 0.47, local)
    if vertical:
        look(19.15 - 1.84 * v - 7.11 * reveal, 80, 1.6)
        tile = (0.475 - 0.85 * reveal, 0.355 - 0.63 * reveal)
        tilt = (42 + 11 * v - 12 * approach, 5 - 9 * v, 4 - 7 * v)
        aim = (0.521 - 0.018 * v, 0.652 - 0.016 * v)
        destination = (0.495, 0.591)
    else:
        look(15.85 - 2.62 * v - 3 * reveal, 80, 1.46)
        tile = (0.272 - 0.668 * reveal, 0.604 + 0.020 * v)
        tilt = (6 + 3 * v, 42 + 11 * v - 12 * approach, -4 + 7 * v)
        aim = (0.633 - 0.032 * v, 0.496 + 0.024 * v)
        destination = (0.72, 0.515)
    framed(qr, tile, tilt, z=0.76, focus=False)
    z = -0.52
    scale = width * (depth - z) / depth
    centre = Vector((scale * (aim[0] - 0.5) * gate[0], scale * (0.5 - aim[1]) * gate[1], z))
    direction = (qr.location - centre).normalized()
    yaw = degrees(acos(-direction.z))
    roll = (degrees(atan2(direction.y, direction.x)) % 360) - 180
    # During the scan the centre of the printed aperture and the centre
    # of the tile are exactly collinear with the camera's local -Z axis.
    rotation = product_rotation(0, yaw + 39 * approach, roll - 12 * approach).to_quaternion()
    start = centre - rotation @ Vector((0, 0.48, -0.90))
    framed(hero, destination, (-5, -13, -5), anchor=(0, 0.139, 0.90))
    hero.location = start.lerp(hero.location, reveal)
    hero.rotation_quaternion = rotation.slerp(hero.rotation_quaternion, reveal)
    plug.location.y = 0
    if approach == 0 and reveal == 0:
        lens = hero.location + hero.rotation_quaternion @ Vector((0, 0.48, -0.605))
        optical_axis = hero.rotation_quaternion @ Vector((0, 0, -1))
        assert optical_axis.dot((qr.location - lens).normalized()) > 0.99999
    cam_data.dof.focus_distance = depth - mix(
        0.16, (hero.location + hero.rotation_quaternion @ Vector((0, 0.139, 0.90))).z, reveal
    )


def camera(t, idx):
    # Positions are measured as fractions of the frame. All moves run continuously within a shot.
    local = t - CUTS[idx]
    duration = CUTS[idx + 1] - CUTS[idx]
    v = linear(local / duration)
    a, b, c, d, e, f = 0.37, 0.48, 0.54, 0.49, 0.52, 0.36
    ambient = 0.17
    pose(shell)
    pose(board)
    pose(eye)
    pose(plug, (0, -45, 0))
    pose(die, (0, 0, 65))
    pose(paper, (0, 0, 65))
    pose(qr, (0, 0, 65))
    for variant in variants:
        pose(variant, (0, 0, 65))
    scr = None
    if idx in (0, 1):
        opening(t, args.portrait)
        scr = "1_home"
        blend = ease(2.77, 3.43, t)
        travel = linear((t - 3.13) / 1.32)
        wide = (0.21, 0.49, 0.42, 0.65, 0.38, 0.095)
        macro = (0.32, 0.12 + 0.31 * travel, 0.40, 0.32, 0.08, 0.40)
        a, b, c, d, e, f = [mix(x, y, blend) for x, y in zip(wide, macro)]
        ambient = mix(0.09, 0.095, blend)
    elif idx == 2:
        look(4.25 + 2.96 * v, 94, 0.48 + 0.32 * v)
        pose(shell, (26, 0, 0))
        pose(eye, (23, 0, 0))
        framed(
            hero,
            (0.41 + 0.20 * v, 0.52),
            (37 - 21 * v, 207 - 32 * v, 20 - 41 * v),
            (0, 1.6 - 2.7 * v, 0.107),
        )
        a, b, c, d, e, f = 0.32, 0.29, 0.44, 0.47, 0.30, 0.15
        ambient = 0.074
    elif idx == 3:
        q = ease5(1.48, 2.77, local)
        snap = ease(1.28, 1.88, local)
        move = out(0, 0.63, local)
        look(17.6 + 1.15 * move - 1.6 * v - 2.96 * q, 84, 1.60)
        framed(
            hero,
            (0.50 - 0.008 * v + 0.218 * q, 0.385 + 0.011 * v + 0.101 * q),
            (5 + 4 * v - 30 * q, 132 - 18 * v - 72 * q, 6 - 12 * v - 6 * q),
        )
        shell.location.z = -(3.95 + 0.75 * move) * (1 - q)
        board.location.z = (3.87 + 0.65 * move) * (1 - q)
        eye.location.z = board.location.z * snap
        # The camera docks before the display and case meet.
        a, b, c, d, e, f = 0.42, 0.44, 0.45, 0.38, 0.50, 0.23
    elif idx == 4:
        look(14.19 - 3.86 * v, 84, 0.91)
        framed(
            hero,
            (0.710 + 0.027 * v, 0.497 + v * 0.045),
            (-21 + 17 * v, 42 + 109 * (0.40 * v + 0.60 * ease(0, 2.06, local)), -12 + 32 * v),
        )
        a, b, c, d, e, f = [
            mix(p, r, ease(0, 0.37, local))
            for p, r in zip((0.42, 0.44, 0.45, 0.38, 0.50, 0.23), (0.23, 0.52, 0.38, 0.76, 0.53, 0.34))
        ]
        ambient = 0.067
    elif idx in (5, 6, 7):
        scr = tabletop(t)
        swap = ease(12.40, 14.40, t)
        a, b, c, d, e, f = [
            mix(p, r, swap)
            for p, r in zip((0.34, 0.42, 0.44, 0.50, 0.37, 0.09), (0.31, 0.30, 0.45, 0.32, 0.38, 0.09))
        ]
    elif idx == 8:
        transaction(t, args.portrait)
        scr = "7_psbt_overview"
        q = ease5(1.36, 2.50, local)
        a, b, c, d, e, f = [
            mix(p, r, q)
            for p, r in zip((0.28, 0.34, 0.46, 0.39, 0.43, 0.115), (0.12, 0.32, 0.34, 0.34, 0.32, 0.055))
        ]
        ambient = mix(0.17, 0.14, q)
    elif idx == 9:
        q = ease5(1.1, 2.22, local)
        look(10.27 + 0.54 * v - 0.33 * q, 80, 1.37)
        framed(
            hero,
            (0.72 - 0.032 * v, 0.515 - 0.028 * v),
            (-5 + 11 * v, -13 + 17 * v, -5 + 9 * v),
            anchor=(0, 0.139, 0.90),
        )
        plug.location.y = 0
        scr = (
            "7_psbt_overview"
            if local < 1.46
            else ("8_psbt_output_1" if local < 2.50 else "9_psbt_output_2")
        )
        a, b, c, d, e, f = 0.12, 0.32, 0.34, 0.34, 0.32, 0.055
        ambient = 0.14
    elif idx == 10:
        q = ease(0.4, 1.81, local)
        look(6.52 - 1.71 * q + 0.29 * v, 81, 0.57)
        framed(
            hero,
            (0.526 - 0.062 * v, 0.519 + 0.032 * v),
            (-38 + 19 * v, 19 - 29 * v, 11 - 14 * v),
            anchor=(-0.23 + 0.46 * q, -0.66 - 0.373 * q, 0.90),
        )
        plug.location.y = 0
        n = round(23 * ease(0.76, 1.83, local))
        scr = "10_psbt_sign" if not n else f"slide{n:02}"
        a, b, c, d, e, f = 0.19, 0.28, 0.32, 0.48, 0.27, 0.12
        ambient = 0.085
    elif idx == 11:
        q = out(0, 0.89, local)
        look(5.96 + 7.35 * q - 0.82 * v, 76, 1.13)
        framed(
            hero,
            (0.48 - 0.221 * q + 0.027 * v, 0.51 - 0.021 * q),
            (-4 - 14 * q + 9 * v, -10 + 42 * q - 15 * v, -3 + 17 * q - 8 * v),
            anchor=(0, 0.24, 0.63),
        )
        target(hero, (0, 0.139, 0.90))
        plug.location.y = 0
        scr = signed(t)
        a, b, c, d, e, f = 0.28, 0.36, 0.41, 0.30, 0.39, 0.132
    elif idx == 12:
        q = ease5(0.78, 1.81, local)
        pull = ease5(0.42, 1.58, local)
        look(5.76 + 0.81 * v + 7.64 * q, 84, 0.63 + q * 0.43)
        framed(
            hero,
            (0.54 + 0.188 * q, 0.48 + 0.018 * q),
            (-56 + 38 * q + 8 * v, -15 - 21 * q + 16 * v, -51 + 39 * q + 5 * v),
            anchor=(0, -2.945 * (1 - q), 0.32 * q),
        )
        plug.location.y = -9.2 * pull
        scr = signed(t) if local < 0.67 else None
        a, b, c, d, e, f = 0.22, 0.41, 0.40, 0.65, 0.42, 0.19
        ambient = 0.054
    elif idx == 13:
        look(22.8 - 0.96 * v, 90, 1.55)
        for k, ob in enumerate([variants[0], variants[1], variants[2], hero]):
            q = out(-0.38 + 0.122 * k, 1.25 + 0.123 * k, local)
            leave = ease5(2.10 + 0.068 * k, 2.77 + 0.068 * k, local)
            framed(
                ob,
                (
                    0.176 + 0.216 * k + 0.17 * (1 - q),
                    0.607 + 0.48 * (1 - q) - 1.04 * leave + 0.018 * sin(5 * v + k),
                ),
                (17 + 4 * k + 10 * v, 45 + 75 * q + 30 * v + 18 * leave, -7 + 14 * v + 13 * leave),
                z=-0.28 * abs(k - 1.5),
                focus=False,
            )
        a, b, c, d, e, f = 0.42, 0.44, 0.46, 0.46, 0.46, 0.23
    return scr, ambient, (a, b, c, d, e, f)


def portrait_camera(t, idx, scr):
    # The long axis of the film gate is now vertical. A new shot layout keeps
    # every object upright except for the stack, which turns as the case closes.
    local = t - CUTS[idx]
    v = linear(local / (CUTS[idx + 1] - CUTS[idx]))
    if idx == 3:
        q = ease5(1.48, 2.77, local)
        move = out(0, 0.63, local)
        look(18.28 + 1.00 * move - 1.3 * v - 7.06 * q * q, 84, 1.8)
        framed(
            hero,
            (0.495 + 0.005 * v, 0.56 + 0.017 * q),
            (7 + 4 * v - 28 * q, 130 - 16 * v - 70 * q, -73 - 14 * v + 75 * q * q),
        )
    elif idx == 7:
        q = out(0, 0.86, local)
        closer = ease(0.87, 3.8, local)
        look(10.33 + 6.6 * q - 5.3 * closer, 75, 1.6)
        leave = ease5(1.7, 2.52, local)
        framed(
            paper,
            (0.484 - 0.015 * v - 1.39 * leave, 0.463 - 0.067 * q - 0.026 * closer - 0.11 * leave),
            (-16 + 15 * v, 12 - 22 * v, 6 - 12 * v + 21 * leave),
            z=-2.25,
            focus=False,
        )
        framed(
            hero,
            (1.32 - 0.785 * q - 0.05 * v, 0.74 - 0.072 * q - 0.084 * closer),
            (-12 + 8 * v, -43 + 32 * q + 8 * v, -17 + 9 * q + 5 * v),
        )
        target(hero, (0, 0.15, 0.90))
    elif idx == 9:
        look(10.2 - 0.63 * v, 80, 1.51)
        framed(
            hero,
            (0.495, 0.591 - 0.011 * v),
            (-5 + 11 * v, -13 + 17 * v, -5 + 9 * v),
            anchor=(0, 0.139, 0.90),
        )
    elif idx == 10:
        q = ease(0.4, 1.81, local)
        look(8.06 - 1.46 * q + 0.29 * v, 81, 0.83)
        framed(
            hero,
            (0.509 - 0.024 * v, 0.56 - 0.013 * v),
            (-30 + 17 * v, 15 - 23 * v, 8 - 11 * v),
            anchor=(-0.105 + 0.21 * q, -0.66 - 0.373 * q, 0.90),
        )
    elif idx == 11:
        # Keep all eight original signed fragments in the two-second phone cut.
        scr = signed(25.5 + local * 1.25)
        q = out(0, 0.89, local)
        look(7.23 + 4.18 * q - 0.81 * v, 76, 1.34)
        framed(
            hero,
            (0.487 + 0.022 * q - 0.024 * v, 0.519 + 0.082 * q),
            (-4 - 14 * q + 9 * v, -10 + 42 * q - 15 * v, -3 + 17 * q - 8 * v),
            anchor=(0, 0.24, 0.63),
        )
        target(hero, (0, 0.139, 0.90))
    elif idx == 12:
        q = ease5(0.78, 1.81, local)
        look(6.97 + 1.16 * v + 3.99 * q, 84, 0.72 + q * 0.52)
        framed(
            hero,
            (0.543 - 0.052 * q, 0.50 + 0.092 * q),
            (-47 + 28 * q + 9 * v, -12 + 51 * q - 12 * v, -46 + 66 * q - 9 * v),
            anchor=(0, -2.945 * (1 - q), 0.32 * q),
        )
    return scr


def screen_path(s):
    if s is None:
        return None
    return ("work/" if s.startswith(("word", "slide", "signed")) else "assets/") + s + ".png"


def keying(k, idx, previous):
    t = source_time(k / FPS, idx) if args.portrait else k / FPS
    scr, amb, ls = camera(t, idx)
    if args.portrait:
        scr = portrait_camera(t, idx, scr)
    dock(k, eye, ramp(1.51, 2.185, t - CUTS[3]) if idx == 3 else 1)
    for o in objects:
        if o.name in previous and o.rotation_quaternion.dot(previous[o.name]) < 0:
            o.rotation_quaternion.negate()
        previous[o.name] = o.rotation_quaternion.copy()
        o.keyframe_insert("location", frame=k)
        o.keyframe_insert("rotation_quaternion", frame=k)
    cam_data.keyframe_insert("lens", frame=k)
    cam_data.dof.keyframe_insert("focus_distance", frame=k)
    cam_data.dof.keyframe_insert("aperture_fstop", frame=k)
    return scr, amb, ls


def visibility(idx):
    for prop, visible in [
        (hero, True),
        (plug, idx in {0, 1, 5, 6, 7, 8, 9, 10, 11, 12}),
        (paper, idx in (5, 6, 7)),
        (die, idx in (5, 6, 7) and not args.portrait),
        (qr, idx == 8),
    ] + [(variant, idx == 13) for variant in variants]:
        for child in prop.children_recursive:
            child.hide_render = not visible
    if idx == 2:
        shell.hide_render = True
        for child in eye.children_recursive:
            child.hide_render = True


def lighting(f, idx, amb, ls, animate=False):
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = amb
    for lamp, mult, base in zip(lights, ls, power):
        lamp.data.energy = mult * base
    glint.data.energy = 0
    if idx in (0, 1):
        u = linear((f / FPS - 3.13) / 1.32)
        glint.data.energy = 96 * ease(0, 0.21, u) * (1 - ease(0.68, 1, u))
        glint.location = (-3.7 + 7.7 * u, 1.1 - 0.7 * u, 4.0)
        glint.rotation_euler = (-glint.location).to_track_quat("-Z", "Y").to_euler()
        glint.rotation_euler.rotate_axis("Z", 0.43)

    if animate:
        world.node_tree.nodes["Background"].inputs["Strength"].keyframe_insert("default_value", frame=f)
        for lamp in [*lights, glint]:
            lamp.data.keyframe_insert("energy", frame=f)
        if idx in (0, 1):
            glint.keyframe_insert("location", frame=f)
            glint.keyframe_insert("rotation_euler", frame=f)


if args.blend:
    from studio import bake_device

    bake_device(args.blend, args.portrait, keying, visibility, lighting, screen_path)
    sys.exit(0)

print("Ready to render", len(frames), "frames", scene.cycles.device, flush=True)
start = time.monotonic()
grid = None
for idx in sorted({get_shot(f / FPS) for f in frames}):
    if idx == 10:
        grid, _ = aperture(screen_tex, screen_bsdf)
    if grid is not None:
        grid.default_value = float(idx == 10)
    take = [f for f in frames if get_shot(f / FPS) == idx]
    for o in [*objects, cam_data]:
        o.animation_data_clear()
    keys = {}
    previous = {}
    visibility(idx)
    for k in range(min(take) - 1, max(take) + 2):
        keys[k] = keying(k, idx, previous)
    for f in take:
        scene.frame_set(f)
        scr, amb, ls = keys[f]
        lighting(f, idx, amb, ls)
        display(screen_path(scr))
        if args.save and f == take[0]:
            bpy.ops.file.pack_all()
            bpy.ops.wm.save_as_mainfile(filepath=str(folder / f"stage-{f:04d}.blend"))
        temp = folder / f".{f:04d}.png"
        scene.render.filepath = str(temp)
        tick = time.monotonic()
        bpy.ops.render.render(write_still=True)
        temp.replace(folder / f"{f:04d}.png")
        print(
            "Frame",
            f,
            "shot",
            idx,
            scr,
            "took",
            round(time.monotonic() - tick, 2),
            "elapsed",
            round(time.monotonic() - start, 1),
            flush=True,
        )
