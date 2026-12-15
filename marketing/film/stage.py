"""Centimetre-scale product stage for Goldfish. Camera is looking down -Z, +Y up."""

import os
import sys
from math import pi
from math import radians as rad
from pathlib import Path

import bpy

import hardware

# Loading bpy registers bmesh and mathutils in the Python runtime.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "renders"))
import bmesh
import device as kit
from device import cam, cam_data, mat, rounded_box, scene
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
os.chdir(HERE)


def product_rotation(x, y, z):
    """Turn, tilt, then roll the object around the viewing axis, in degrees."""
    return (
        Matrix.Rotation(rad(z), 3, "Z") @ Matrix.Rotation(rad(x), 3, "X") @ Matrix.Rotation(rad(y), 3, "Y")
    )


def link(obj, parent=None, pos=(0, 0, 0)):
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


def group(name, parent=None, pos=(0, 0, 0)):
    return link(bpy.data.objects.new(name, None), parent, pos)


def box(name, size, pos, surface, parent, radius=0, edge=0, axis="z", top=0):
    if radius > 0:
        return rounded_box(name, *size, radius, edge, surface, parent, pos, top_edge=top, axis=axis)
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    ob = link(bpy.data.objects.new(name, mesh), parent, pos)
    mesh.materials.append(surface)
    if edge > 0:
        mod = ob.modifiers.new("Round", "BEVEL")
        mod.width = edge
        mod.segments = 4
        mod.harden_normals = True
        ob.modifiers.new("Normals", "WEIGHTED_NORMAL").keep_sharp = True
    return ob


def tube(name, r, d, pos, surface, parent, bevel=0.004, n=64):
    m = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=n, radius1=r, radius2=r, depth=d)
    bm.to_mesh(m)
    bm.free()
    ob = link(bpy.data.objects.new(name, m), parent, pos)
    for p in m.polygons:
        p.use_smooth = abs(p.normal.z) < 0.5
    if bevel:
        b = ob.modifiers.new("Edge", "BEVEL")
        b.width = bevel
        b.segments = 4
        b.harden_normals = True
    m.materials.append(surface)
    return ob


def ball(name, radii, pos, surface, parent, n=48):
    m = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=n, v_segments=n // 2, radius=1)
    bm.to_mesh(m)
    bm.free()
    ob = link(bpy.data.objects.new(name, m), parent, pos)
    ob.scale = radii
    for p in m.polygons:
        p.use_smooth = True
    m.materials.append(surface)
    return ob


def plane(name, w, h, pos, surface, parent):
    m = bpy.data.meshes.new(name)
    m.from_pydata(
        [(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)], [], [(0, 1, 2, 3)]
    )
    uv = m.uv_layers.new()
    for i, coords in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = coords
    m.materials.append(surface)
    return link(bpy.data.objects.new(name, m), parent, pos)


def surface(name, rgb, rough=0.45, metal=0, coat=0, spec=0.5):
    m = mat(name, (*rgb, 1), rough, metal, coat)
    m.node_tree.nodes.get("Principled BSDF").inputs["Specular IOR Level"].default_value = spec
    return m


def texmat(name, path, emission=0, rough=0.5, spec=0.25):
    m = surface(name, (0.001, 0.002, 0.003), rough, spec=spec)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(Path(path).resolve()), check_existing=True)
    tex.extension = "EXTEND"
    if emission:
        nt.links.new(tex.outputs["Color"], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = emission
    else:
        nt.links.new(tex.outputs["Color"], p.inputs["Base Color"])
    return m, tex


def filament(name, rgb):
    m = surface(name, rgb, 0.42, spec=0.39)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.bands_direction = "Z"
    # Printed wall planes carry a subtle 0.16 mm layer pitch. The model's native units are mm.
    wave.inputs["Scale"].default_value = 2 * pi / (0.16 * 20)
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.21
    bump.inputs["Distance"].default_value = 0.0024
    bump.invert = True
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 14
    noise.inputs["Detail"].default_value = 2
    fine = nt.nodes.new("ShaderNodeBump")
    fine.inputs["Strength"].default_value = 0.16
    fine.inputs["Distance"].default_value = 0.001
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], fine.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], fine.inputs["Normal"])
    nt.links.new(fine.outputs["Normal"], p.inputs["Normal"])
    return m


bpy.ops.wm.stl_import(filepath=str(HERE / "work/case.stl"))
SOURCE = bpy.context.selected_objects[0]
SOURCE.scale = (0.1, 0.1, 0.1)
bpy.ops.object.shade_smooth_by_angle(angle=rad(35))
SOURCE.hide_render = SOURCE.hide_viewport = True
SOURCE.data.materials.append(None)
Orange = filament("Tangerine", (1, 0.174, 0.022))
Pearl = filament("Pearl", (0.76, 0.735, 0.68))
Blue = filament("Lagoon", (0.003, 0.205, 0.65))
Black = filament("Graphite", (0.034, 0.035, 0.038))
Glass = surface("2.5D glass", (0.0027, 0.0038, 0.0052), 0.068, spec=0.31)
Dark = surface("ABS", (0.009, 0.011, 0.016), 0.48)
Cable = surface("Cable", (0.015, 0.018, 0.024), 0.52)
Cap = surface("Gunmetal", (0.036, 0.04, 0.05), 0.29, 0.68)
Chrome = surface("Steel", (0.47, 0.52, 0.57), 0.22, 0.91)
Gold = surface("Gold pads", (0.95, 0.60, 0.21), 0.27, 0.89)
Copper = surface("Flex", (0.68, 0.24, 0.036), 0.34, 0.4)
Lens = surface("Coated lens", (0.004, 0.01, 0.04), 0.038, 0.22, 0.33)
PCB = surface("Blue solder mask", (0.014, 0.062, 0.27), 0.41)
Yellow = surface("Headers", (0.91, 0.57, 0.022), 0.41)
Warm = surface("Ceramic", (0.79, 0.76, 0.69), 0.55)
White = surface("Porcelain", (0.83, 0.88, 0.93), 0.26)
Brass = surface("Brass", (0.72, 0.36, 0.078), 0.34, 0.62)
disp, screen_tex = texmat("IPS display", "assets/1_home.png", 0.96, 0.07, 0.31)
screen_bsdf = disp.node_tree.nodes["Principled BSDF"]
screen_bsdf.inputs["Base Color"].default_value = (0.0027, 0.0038, 0.0052, 1)
screen_tex.interpolation = "Linear"


def display(path):
    if not path:
        screen_bsdf.inputs["Emission Strength"].default_value = 0
        return
    screen_tex.image = bpy.data.images.load(str(Path(path).resolve()), check_existing=True)
    screen_bsdf.inputs["Emission Strength"].default_value = 0.94


def lens(eye, full):
    center = 0.48
    box("Camera module", (0.85, 0.85, 0.384), (0, center, -1.194), Dark, eye, 0.055, 0.014)
    for i, (r, z, h, material) in enumerate(
        [
            (0.314, -1.406, 0.042, Dark),
            (0.297, -1.448, 0.055, Cap),
            (0.292, -1.484, 0.025, Dark),
            (0.271, -1.497, 0.011, Cap),
            (0.257, -1.503, 0.004, Dark),
            (0.226, -1.506, 0.005, Cap),
            (0.219, -1.509, 0.006, Dark),
            (0.192, -1.512, 0.006, Lens),
            (0.148, -1.515, 0.006, Dark),
        ]
    ):
        # The lens front sits 0.30 mm behind the printed collar of the new shell.
        height = h * 0.805
        axial = -1.386 + (z + 1.386) * 0.805
        tube("Lens ring", r, height, (0, center, axial), material, eye, min(height * 0.35, 0.004), 128)
    ball("Optical coating", (0.134, 0.134, 0.028), (0, center, -1.477), Lens, eye, 80)
    if not full:
        return
    hardware.flexible_circuit(eye)


def board(g):
    tin = surface("Satin tin", (0.382, 0.406, 0.437), 0.38, 0.60, spec=0.34)
    steel = surface("Shield", (0.326, 0.343, 0.355), 0.46, 0.65, spec=0.35)

    # Component layout from the website's assembly model (back-view x = -world x).
    box("LCD", (3.5, 4.82, 0.448), (0, 0, -0.335), tin, g, 0.10, 0.018)
    box("Solder mask", (3.5, 4.82, 0.16), (0, 0, -0.64), PCB, g, 0.1, 0.008)
    face = texmat("Silkscreen", "work/pcb.png", rough=0.38)[0]
    plane("Silk", 3.49, 4.80, (0, 0, -0.721), face, g).rotation_euler.y = pi
    box("Display flex", (2.34, 0.075, 0.275), (0, -2.433, -0.253), Copper, g, 0.02, 0.008)

    def part(x, y, w, d, h, material, bevel=0.05, name="Component", base=7.2):
        return box(
            name,
            (w * 0.1, d * 0.1, h * 0.1),
            (-x * 0.1, y * 0.1, -(base + h / 2) * 0.1),
            material,
            g,
            edge=bevel * 0.1,
        )

    for sx in [-1, 1]:
        for sy in [-1, 1]:
            hardware.standoff(g, sx * 1.45, sy * 2.11)
        for k in range(14):
            y = 16.51 - 2.54 * k
            part(15.24 * sx, y, 2.50, 2.5, 2.5, Yellow, 0.18, "Header")
        part(9.45 * sx, -22.6, 4.2, 3, 1.6, tin)
        part(9.45 * sx, -23.5, 2, 1.6, 2.0, Warm, 0.11)
    part(0, 14.7, 7, 7, 0.9, Dark, 0.12, "RP2350")
    top = texmat("Etched IC", "work/chip.png", rough=0.51, spec=0.28)[0]
    plane("IC face", 0.67, 0.67, (0, 1.47, -0.8103), top, g).rotation_euler.y = pi
    for k in range(14):
        for sx in [-1, 1]:
            part(3.55 * sx, 11.45 + k * 0.5, 0.47, 0.21, 0.23, tin, 0.025)
            part(3.25 - k * 0.5, 14.7 + 3.55 * sx, 0.21, 0.47, 0.23, tin, 0.025)
    tube("Index", 0.028, 0.002, (0.261, 1.72, -0.811), Cap, g, 0.0004)
    part(-9.3, 5, 5.3, 5.3, 1.9, Dark)
    for sx in [-1, 1]:
        for k in range(4):
            part(-9.3 + sx * 2.97, 3.14 + k * 1.26, 1.7, 0.58, 0.64, tin)
    part(0.25, 6.3, 11.78, 5.28, 2.54, Dark, 0.1, "Card slot")
    part(0.25, 6.36, 11.88, 5.22, 0.25, steel, 0.10, "Brushed shield", 9.75)
    for i in [-1, 1]:
        part(0.25 + 5.87 * i, 6.42, 0.19, 4.99, 2.74, steel, 0.065, "Fold")
        part(0.25 + 4.16 * i, 4.15, 0.42, 0.93, 0.061, Cap, 0.02, "Lock", 9.99)
        part(0.25 + 4.16 * i, 4.15, 0.31, 0.52, 0.064, tin, 0.02, "Clip", 10.01)
    for k in range(8):
        part(-2.6 + k * 0.8, 3.48, 0.36, 1.52, 0.47, tin, 0.04, "Slot leg")

    part(7.65, -1.5, 8.1, 4.4, 2.8, Warm)
    part(7.65, -1.5, 6.45, 3, 0.12, Dark, 0.02, base=10)
    for sx in [-1, 1]:
        part(7.65 + sx * 2.18, -1.5, 0.57, 2.73, 0.245, Warm, 0.06, "Keyway", 10.0)
        part(7.65 + sx * 3.47, -1.5, 0.71, 2.54, 0.18, Dark, 0.022, "Groove", 10.0)
        part(7.65 + sx * 4.25, -1.84, 0.56, 1.73, 0.41, tin, 0.033, "Cover contact")
    for dx in [-1, 1]:
        part(7.65 + dx, -1.5, 0.4, 1.9, 0.2, Gold, 0.02, base=10.12)
    for c in [
        (0, -0.6, 3, 3, 0.9),
        (-10.3, -2, 3, 2.6, 1.5),
        (-5.8, -2, 3, 2.6, 1.5),
        (-6.1, 16.6, 1.8, 3.6, 1.1),
        (7.6, 11.3, 1.6, 2.9, 1),
        (-10.7, -8.4, 2.6, 2.6, 1.6),
        (10.5, -12.5, 2.6, 2.6, 1.6),
        (9.4, -16.1, 3.2, 3.2, 0.9),
    ]:
        part(*c, Dark)
    part(7.6, 14.9, 3.2, 2.5, 0.8, tin, 0.18)
    hardware.headers(g, tin)
    hardware.smd_array(g, tin)
    hardware.socket(g, part, tin)


def cable(g):
    plug = group("USB-C power", g)
    box("Plug housing", (1.14, 1.82, 0.618), (0, -3.66, -0.883), Cable, plug, 0.292, 0.061, axis="y")
    box("Shoulder", (1.06, 0.075, 0.535), (0, -2.757, -0.883), Dark, plug, 0.259, 0.017, axis="y")
    box("USB-C plug", (0.818, 0.671, 0.254), (0, -2.402, -0.883), Chrome, plug, 0.125, 0.014, axis="y")
    box("Insulator", (0.711, 0.012, 0.169), (0, -2.066, -0.883), Dark, plug, 0.083, 0.002, axis="y")
    for i in range(2):
        box(
            "Retainer",
            (0.52, 0.037, 0.396),
            (0, -4.58 - 0.36 * i, -0.883),
            Cap,
            plug,
            0.19,
            0.006,
            axis="y",
        )
    box("Boot", (0.508, 0.37, 0.391), (0, -4.766, -0.883), Cable, plug, 0.192, 0.042, axis="y")
    for i in range(3):
        box(
            "Groove",
            (0.507, 0.021, 0.393),
            (0, -4.689 - 0.08 * i, -0.883),
            Dark,
            plug,
            0.19,
            0.004,
            axis="y",
        )
    curve = bpy.data.curves.new("Cord", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.151
    curve.bevel_resolution = 5
    curve.resolution_u = 20
    sp = curve.splines.new("BEZIER")
    pts = [
        (0, -4.9, -0.883),
        (0, -5.7, -0.883),
        (0.15, -7, -0.925),
        (1.2, -10, -1.1),
        (2.3, -15, -1.3),
        (2.0, -29, -3),
    ]
    sp.bezier_points.add(len(pts) - 1)
    for pt, co in zip(sp.bezier_points, pts):
        pt.co = co
        pt.handle_left_type = pt.handle_right_type = "AUTO"
    curve.materials.append(Cable)
    link(bpy.data.objects.new("USB cable", curve), plug)
    return plug


def device(name, material, full=False, cord=False, display_on=True):
    root = group(name)
    datum = group("Datum", root, (0, 0, 0.90))
    shell = SOURCE.copy()
    link(shell, datum)
    shell.name = name + " | printed case"
    shell.hide_render = shell.hide_viewport = False
    shell.material_slots[0].link = "OBJECT"
    shell.material_slots[0].material = material
    glass = group("Touchscreen + board", datum)
    box("Cover glass", (3.71, 5.87, 0.11), (0, 0, -0.055), Glass, glass, 0.26, 0.002, top=0.083)
    if display_on:
        plane("240 x 320", 3.10, 4.12, (0, 0.139, 0.0005), disp, glass)
    kit.usb_receptacle(name, glass)
    if full:
        board(glass)
    else:
        box("Core", (3.32, 4.41, 1.29), (0, 0.24, -0.80), Dark, glass, 0.12)
    optical = group("Camera", datum)
    lens(optical, full)
    plug = cable(datum) if cord else None
    return root, shell, glass, optical, plug


def prop_card():
    mat_card, _ = texmat("Paper", "../renders/assets/word_card.png", rough=0.79, spec=0.2)
    root = group("Handwritten backup")
    ob = plane("Card", 8.56, 5.4, (0, 0, 0), mat_card, root)
    b = ob.modifiers.new("Corner", "BEVEL")
    b.affect = "VERTICES"
    b.width = 0.30
    b.segments = 14
    s = ob.modifiers.new("Stock", "SOLIDIFY")
    s.thickness = 0.035
    return root


def prop_die():
    die = group("D6")
    box("Die", (1.6, 1.6, 1.6), (0, 0, 0), White, die, 0.228, 0.186)
    pips = [[4], [0, 8], [0, 4, 8], [0, 2, 6, 8], [0, 2, 4, 6, 8], [0, 2, 3, 5, 6, 8]]
    for i, angle in enumerate([(0, 0, 0), (0, 90, 0), (90, 0, 0), (-90, 0, 0), (0, -90, 0), (0, 180, 0)]):
        face = group("Face", die)
        face.rotation_euler = tuple(map(rad, angle))
        for j in pips[i]:
            tube(
                "Inlaid pip",
                0.118,
                0.009,
                (((j % 3) - 1) * 0.434, (j // 3 - 1) * 0.434, 0.80),
                Dark if i else surface("Single", (0.94, 0.15, 0.014)),
                face,
                0.004,
                48,
            )
    return die


def qr_prop():
    root = group("Transaction from wallet")
    material, _ = texmat("Wallet QR", "work/tx.png", emission=0.93, spec=0.06)
    box("QR tile", (5.13, 5.13, 0.14), (0, 0, -0.074), White, root, 0.31, 0.05)
    plane("Unsigned transaction", 4.98, 4.98, (0, 0, 0), material, root)
    return root


def setup(width, samples, gpu=True, blur=False):
    if gpu:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("METAL", "OPTIX", "CUDA", "HIP"):
            try:
                pr.compute_device_type = backend
                pr.refresh_devices()
                if any(d.type == backend for d in pr.devices):
                    for d in pr.devices:
                        d.use = d.type == backend
                    scene.cycles.device = "GPU"
                    break
            except TypeError:
                pass
    else:
        scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = samples >= 12
    scene.cycles.adaptive_threshold = 0.026
    scene.cycles.adaptive_min_samples = 6
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.sample_clamp_indirect = 2
    scene.cycles.use_denoising = True
    scene.cycles.use_animated_seed = False
    scene.render.resolution_x = width
    scene.render.resolution_y = width * 9 // 16
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.compression = 12
    scene.render.fps = 30
    scene.render.use_motion_blur = blur
    scene.render.motion_blur_shutter = 0.43
    scene.render.dither_intensity = 0.5
    cam.rotation_euler = (0, 0, 0)
    cam_data.sensor_width = 36
    cam_data.clip_start = 0.025
    cam_data.dof.aperture_blades = 9
    world = bpy.data.worlds.new("Studio ambient")
    world.use_nodes = True
    scene.world = world
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.48, 0.61, 0.8, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.24
    return world


def light(name, position, size, energy, color):
    l = bpy.data.lights.new(name, "AREA")
    l.shape = "RECTANGLE"
    l.size, l.size_y = size
    l.color = color
    l.energy = energy
    o = link(bpy.data.objects.new(name, l), None, position)
    o.rotation_euler = (-Vector(position)).to_track_quat("-Z", "Y").to_euler()
    return o


def studio():
    return [
        light("Left softbox", (-10, 6, 8), (8, 15), 2900, (1, 0.96, 0.93)),
        light("Right ribbon", (9, 2, 4), (2, 13), 1230, (0.82, 0.91, 1)),
        light("Above", (1, 9, -3), (12, 4), 2050, (1, 0.96, 0.88)),
        light("Cool edge", (-6, 1, -7), (3, 12), 2350, (0.63, 0.8, 1)),
        light("Lower bounce", (1, -8, 3), (10, 6), 520, (1, 0.70, 0.51)),
        light("Reflection", (-4, 5, 10), (14, 1.0), 385, (0.85, 0.94, 1)),
    ]
