"""Small-scale hardware in the exploded views. Values on the board are in back-view mm."""

from math import cos, pi, sin

import bpy

from timeline import ease, ease5


def profile(name, parent, x, y, steps, points, material):
    """Turn a radial profile, allowing the camera to see into each brass bore."""
    from stage import link

    vertices = []
    faces = []
    for r, z in points:
        for i in range(steps):
            a = 2 * pi * i / steps
            vertices.append((r * cos(a), r * sin(a), z))
    for j in range(len(points) - 1):
        for i in range(steps):
            a = j * steps + i
            b = j * steps + (i + 1) % steps
            faces.append((a, a + steps, b + steps, b))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    link(bpy.data.objects.new(name, mesh), parent, (x, y, 0))
    for poly in mesh.polygons:
        poly.use_smooth = True


def standoff(parent, x, y):
    from stage import Dark, Gold, tube

    points = [
        (0.158, -0.719),
        (0.166, -0.724),
        (0.168, -0.731),
        (0.168, -0.984),
        (0.167, -0.992),
        (0.161, -0.998),
        (0.155, -1),
        (0.12, -1),
        (0.111, -0.996),
        (0.101, -0.986),
        (0.095, -0.978),
    ]
    for j in range(6):
        z = -0.978 + j * 0.037
        points.extend(
            [
                (0.091, z + 0.006),
                (0.091, z + 0.011),
                (0.098, z + 0.015),
                (0.099, z + 0.022),
                (0.096, z + 0.027),
            ]
        )
    points.append((0.092, -0.722))
    profile("M2 brass standoff", parent, x, y, 64, points, Gold)
    tube("Socket bottom", 0.102, 0.004, (x, y, -0.73), Dark, parent, 0.001)
    tube("Seat", 0.195, 0.017, (x, y, -0.726), Gold, parent, 0.004)


def headers(parent, tin):
    from stage import link

    # The tips have four cut faces which catch the key as the board passes.
    vertices, faces = [], []
    for sign in (-1, 1):
        for k in range(14):
            first = len(vertices)
            for scale, depth in [(0.032, 0.953), (0.032, 1.543), (0.017, 1.584)]:
                for x, y in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
                    vertices.append((sign * 1.524 + x * scale, 1.651 - k * 0.254 + y * scale, -depth))
            for ring in [0, 4]:
                for j in range(4):
                    a = first + ring + j
                    b = first + ring + (j + 1) % 4
                    faces.append((a, a + 4, b + 4, b))
            faces.append(tuple(first + i for i in [8, 11, 10, 9]))
    mesh = bpy.data.meshes.new("Contacts")
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(tin)
    pins = link(bpy.data.objects.new("2 × 14 plated contacts", mesh), parent)
    bevel = pins.modifiers.new("Edges", "BEVEL")
    bevel.width = 0.0042
    bevel.segments = 3
    bevel.harden_normals = True
    pins.modifiers.new("Normals", "WEIGHTED_NORMAL").keep_sharp = True


def socket(parent, part, tin):
    from stage import Cap, Dark, Warm, box, group

    # The two mouldings leave a gap for the ribbon to enter, just above the board.
    part(0, -10.12, 16.5, 3.04, 0.71, Warm, 0.11, "Socket base")
    part(0, -10.12, 16.5, 3.04, 0.77, Warm, 0.10, "Socket cap", base=8.43)
    part(0, -11.23, 13.2, 0.39, 0.61, Dark, 0.03, "Slot", base=7.83)
    for sx in (-1, 1):
        part(sx * 7.62, -10.84, 1.26, 4.52, 1.66, Warm, 0.08, "Socket edge")
        part(sx * 8.01, -11.67, 0.67, 2.13, 0.37, tin, 0.03, "Hold down", base=8.95)
    latch = group("Ribbon latch", parent, (0, -1.16, -0.87))
    box("Flip lock", (1.445, 0.154, 0.144), (0, -0.077, 0.072), Dark, latch, edge=0.012)
    box("Grip", (1.318, 0.032, 0.018), (0, -0.114, -0.006), Cap, latch, edge=0.005)
    for i in range(24):
        x = 0.50 * i - 5.75
        part(x, -13.21, 0.268, 1.23, 0.36, tin, 0.024, "Camera pad")
        part(x, -8.865, 0.18, 0.57, 0.23, tin, 0.014, "Spring", base=7.86)


def smd_array(parent, tin):
    from stage import Brass, Dark, Warm, link

    # One bevelled mesh for the three sections of each surface-mount package.
    coords = [
        (-8.3, -16.6),
        (-11.2, -16.6),
        (-3.4, -17.31),
        (4.6, -17.6),
        (11.04, -9.2),
        (-11.25, 1.5),
        (2.84, 19.45),
        (-2.4, 19.2),
        (10.47, 6.5),
        (-7.92, 16.92),
        (-5.07, 13.2),
        (-5.07, 12.1),
        (-7.88, 10.05),
        (-5.85, 10.05),
        (4.95, 19),
        (5.4, 17.92),
        (7.63, 17.92),
        (9.91, 17.92),
        (4.98, 16.67),
        (7.63, 16.91),
        (10.1, 16.74),
        (5.23, 15.37),
        (5.23, 14.14),
        (10.36, 14.71),
        (10.11, 12.98),
        (10.02, 11.86),
        (5.15, 10.45),
        (9.93, 10.52),
        (8.87, 8.52),
        (10.9, 8.52),
        (-10.9, 0.45),
        (-8.1, 0.29),
        (-5.66, 0.47),
        (-3.08, 0.32),
        (-3.28, -1.22),
        (-3.15, -3.04),
        (-5.27, -4.18),
        (-7.45, -4.17),
        (-10.68, -4.18),
        (-10.63, -5.45),
        (-7.65, -5.47),
        (-5.23, -5.49),
        (-1.18, -3.38),
        (1.17, -3.38),
        (0.45, -4.66),
        (2.64, -5.28),
        (7.42, -6.84),
        (9.73, -6.64),
        (10.83, -7.91),
        (-10.85, -10.55),
        (-11.20, -11.77),
        (-10.93, -13.25),
        (9.67, -9.73),
        (10.94, -14.56),
        (5.89, -15.88),
        (6.12, -17.35),
        (1.19, -17.01),
        (-1.3, -16.52),
        (-5.76, -15.28),
        (-10.9, -14.44),
        (-6.14, -20.3),
        (6.35, -20.3),
        (-7.74, -18.0),
        (-4.33, 1.98),
    ]
    vertices, faces, slots = [], [], []

    def block(x, y, z, w, d, h, slot):
        i = len(vertices)
        for k in (-1, 1):
            for a, b in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
                vertices.append(((-x + w * a / 2) * 0.1, (y + d * b / 2) * 0.1, (-z + h * k / 2) * 0.1))
        for side in [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
            faces.append(tuple(i + v for v in side))
            slots.append(slot)

    for i, (x, y) in enumerate(coords):
        scale = 1 if i < 9 else (0.89 if i % 4 == 0 else 0.7)
        for a in [-1, 1]:
            block(
                x + a * 0.651 * scale,
                y,
                7.23 + 0.307 * scale,
                0.361 * scale,
                0.928 * scale,
                0.619 * scale,
                0,
            )
        block(x, y, 7.23 + 0.31 * scale, 0.97 * scale, 0.908 * scale, 0.58 * scale, [1, 2, 1, 2, 3][i % 5])
    mesh = bpy.data.meshes.new("Passive components")
    mesh.from_pydata(vertices, [], faces)
    for m in [tin, Brass, Dark, Warm]:
        mesh.materials.append(m)
    for face, slot in zip(mesh.polygons, slots):
        face.material_index = slot
    ob = link(bpy.data.objects.new("Passives", mesh), parent)
    bevel = ob.modifiers.new("Edge", "BEVEL")
    bevel.width = 0.0042
    bevel.segments = 3
    bevel.harden_normals = True
    ob.modifiers.new("Normals", "WEIGHTED_NORMAL").keep_sharp = True


def flexible_circuit(parent):
    from stage import link, texmat

    # One continuous copper film. Its outer side faces -Z. It widens to
    # the 24-contact tail, which curves into the open connector as it seats.
    label = texmat("Printed polyimide", "work/flex.png", rough=0.42, spec=0.38)[0]
    inward = texmat("Camera contacts", "work/contacts.png", rough=0.36, spec=0.34)[0]
    points = []
    seated = []
    faces = []
    coords = []
    for j in range(41):
        q = j / 40
        y = 0.064 - 1.094 * q
        span = 0.34 + 0.285 * ease(-0.42, -0.68, y)
        z = -1.016 + 0.191 * ease(-0.43, -0.826, y)
        for edge in (1, -1):
            points.append((span * edge, y, -1.016))
            seated.append((span * edge, y, z))
            coords.append((0.50 - edge * span / 1.25, 1 - q))
        if j < 40:
            i = 2 * j
            faces.append((i, i + 2, i + 3, i + 1))
    mesh = bpy.data.meshes.new("Flex")
    mesh.from_pydata(points, [], faces)
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        uv.data[loop.index].uv = coords[loop.vertex_index]
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.materials.append(label)
    mesh.materials.append(inward)
    ob = link(bpy.data.objects.new("Camera ribbon", mesh), parent)
    ob.shape_key_add(name="Free")
    bent = ob.shape_key_add(name="Insert")
    for pt, xyz in zip(bent.data, seated):
        pt.co = xyz
    bent.value = 1
    shell = ob.modifiers.new("Film thickness", "SOLIDIFY")
    shell.thickness = 0.013
    shell.offset = -1
    shell.material_offset = 1


def dock(frame, eye, phase):
    # phase 0 is free, 1 is installed. Leave the slot open until the tip has seated.
    bend = bpy.data.objects["Camera ribbon"].data.shape_keys.key_blocks["Insert"]
    bend.value = ease5(0.015, 0.57, phase)
    bend.keyframe_insert("value", frame=frame)
    latch = bpy.data.objects["Ribbon latch"]
    latch.rotation_euler.x = 1.18 * (1 - ease(0.76, 1, phase))
    latch.keyframe_insert("rotation_euler", frame=frame)
    eye.location.y = 0.182 * (1 - ease5(0.48, 0.81, phase))
