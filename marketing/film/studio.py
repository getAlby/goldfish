"""Bake the live cameras and animated LCD into a portable Blender studio."""

import math
from itertools import pairwise
from pathlib import Path

import bpy
import numpy as np
from PIL import Image

from panel import aperture
from timeline import BEAUTY_END, CUTS, FPS, PORTRAIT, PORTRAIT_END

TITLES = [
    "Less to trust",
    "Turn",
    "Board detail",
    "Assembly",
    "Profile",
    "Dice",
    "Handwritten backup",
    "Read handwriting",
    "Transaction QR",
    "Review",
    "Slide to sign",
    "Signed QR",
    "Disconnect",
    "Case colours",
    "Mark",
]


def set_interpolation(action, interpolation):
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:
                        key.interpolation = interpolation


def lcd_animation(texture, shader, screens, stem):
    """One padded atlas fits every screen bitmap. UVs advance on discrete frames."""
    unique = list(dict.fromkeys(path for path in screens if path))
    cols = 10
    rows = math.ceil(len(unique) / cols)
    pad = 4
    w, h = 240 + 2 * pad, 320 + 2 * pad
    size = (w * cols, h * rows)
    atlas = Image.new("RGB", size)
    positions = {None: (0.0, 0.0, 0.0)}
    for i, path in enumerate(unique):
        x, y = i % cols * w, i // cols * h
        image = np.array(Image.open(path).convert("RGB"))
        assert image.shape[:2] == (320, 240), path
        atlas.paste(Image.fromarray(np.pad(image, ((pad, pad), (pad, pad), (0, 0)), mode="edge")), (x, y))
        positions[path] = ((x + pad) / size[0], 1 - (y + h - pad) / size[1], 0.0)
    Path("work/studio").mkdir(parents=True, exist_ok=True)
    file = Path("work/studio") / f"{stem}-screen.png"
    atlas.save(file)
    atlas_image = bpy.data.images.load(str(file.resolve()), check_existing=True)
    atlas_image.name = f"{stem} | Simulator display"
    texture.image = atlas_image
    grid, uv = aperture(texture, shader)
    tree = shader.id_data
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.name = "Firmware screen"
    mapping.label = "UI frames"
    mapping.location = (-1080, 490)
    mapping.vector_type = "POINT"
    mapping.inputs["Scale"].default_value = (240 / size[0], 320 / size[1], 1.0)
    tree.links.new(uv, mapping.inputs["Vector"])
    tree.links.new(mapping.outputs[0], texture.inputs["Vector"])
    previous = "initial"
    for f, path in enumerate(screens):
        if path == previous:
            continue
        mapping.inputs["Location"].default_value = positions[path]
        mapping.inputs["Location"].keyframe_insert("default_value", frame=f)
        shader.inputs["Emission Strength"].default_value = 0.94 if path else 0
        shader.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)
        grid.default_value = float(bool(path and Path(path).stem.startswith(("10_psbt_sign", "slide"))))
        grid.keyframe_insert("default_value", frame=f)
        previous = path
    set_interpolation(tree.animation_data.action, "CONSTANT")
    print(f"{len(unique)} unique LCD screens embedded", flush=True)


def organize(scene):
    collections = {}
    for ob in list(scene.objects):
        root = ob
        while root.parent:
            root = root.parent
        name = {
            "Goldfish": "02  |  Goldfish",
            "Bone": "04  |  Alternate cases",
            "Graphite": "04  |  Alternate cases",
            "Lagoon": "04  |  Alternate cases",
            "Handwritten backup": "03  |  Props",
            "Transaction from wallet": "03  |  Props",
            "D6": "03  |  Props",
        }.get(root.name, "01  |  Camera and light" if root.type in ("LIGHT", "CAMERA") else "05  |  Mark")
        if name not in collections:
            collections[name] = bpy.data.collections.new(name)
            scene.collection.children.link(collections[name])
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        collections[name].objects.link(ob)
        if ob.type == "EMPTY":
            ob.empty_display_size = 0.33
    for m in bpy.data.materials:
        if not m.node_tree:
            continue
        shader = m.node_tree.nodes.get("Principled BSDF")
        if shader:
            m.diffuse_color = shader.inputs["Base Color"].default_value
            m.metallic = shader.inputs["Metallic"].default_value
            m.roughness = shader.inputs["Roughness"].default_value


def write_project(scene, path, name, start, end, hero):
    import stage

    scene.name = name
    scene.frame_start = start
    scene.frame_end = end
    scene.frame_set(hero)
    scene.camera.data.passepartout_alpha = 1.0
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.01
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.filepath = "//renders/" + name[:2] + "/"
    scene.render.resolution_percentage = 100
    scene.render.use_file_extension = True
    # Remove the two import templates. Every device already owns its linked mesh.
    for o in (stage.SOURCE, stage.kit.CASE_SRC):
        bpy.data.objects.remove(o, do_unlink=True)
    organize(scene)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = scene.camera
    for screen in bpy.data.screens:
        for a in screen.areas:
            if a.type == "VIEW_3D":
                space = a.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                space.region_3d.view_camera_zoom = 8
                space.overlay.show_overlays = False
                space.shading.type = "MATERIAL"
                space.shading.use_scene_lights = True
                space.shading.use_scene_world = True
    for im in list(bpy.data.images):
        if im.source != "FILE":
            continue
        if not im.users:
            bpy.data.images.remove(im)
            continue
        if not im.packed_file:
            im.pack()
        dest = "//textures/" + Path(im.filepath).name
        # Clear the former absolute path from Blender's fixed-size filename fields.
        for packed in im.packed_files:
            packed.filepath = "/" * len(packed.filepath.encode())
            packed.filepath = dest
        im.filepath_raw = "/" * len(im.filepath_raw.encode())
        im.filepath_raw = dest
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path.resolve()), compress=True, relative_remap=False)


def bake_device(path, portrait, keying, visibility, lighting, screen_path):
    import stage

    scene = stage.scene
    screens = []
    stem = "Portrait" if portrait else "Widescreen"
    if portrait:
        timeline = PORTRAIT[:-1]
    else:
        timeline = [(at, i) for i, at in enumerate(CUTS[:-1])]
    previous = {}
    visibility_state = {}
    for (at, i), (stop, _) in pairwise(timeline):
        start = round(at * FPS)
        end = round(stop * FPS) - 1
        scene.timeline_markers.new(TITLES[i], frame=start)
        print(stem, TITLES[i], start, end, flush=True)
        visibility(i)
        for obj in list(scene.objects):
            if obj.type not in ("MESH", "CURVE"):
                continue
            show = not obj.hide_render
            if visibility_state.get(obj.name) == show:
                continue
            obj.hide_viewport = not show
            for prop in ("hide_render", "hide_viewport"):
                obj.keyframe_insert(prop, frame=start)
            visibility_state[obj.name] = show
        # A guard key on either side keeps the motion blur inside a take.
        for f in [start - 0.3, *range(start, end + 1), end + 0.3]:
            scr, amb, ls = keying(f, i, previous)
            if int(f) != f:
                continue
            screens.append(screen_path(scr))
            lighting(f, i, amb, ls, True)
    for act in bpy.data.actions:
        if act.name.startswith(
            (
                "Cam",
                "cam",
                "Camera",
                "Goldfish",
                "Datum",
                "Touchscreen",
                "USB-C power",
                "D6",
                "Handwritten",
                "Transaction",
            )
        ):
            set_interpolation(act, "LINEAR")
    end = (PORTRAIT_END if portrait else BEAUTY_END) - 1
    assert len(screens) == end + 1
    lcd_animation(stage.screen_tex, stage.screen_bsdf, screens, stem)
    name = "03  Portrait" if portrait else "01  Widescreen"
    write_project(scene, path, name, 0, end, 0)
