"""Magnified display detail for the signing close-up."""

from math import tau


def aperture(texture, shader):
    """Build a fixed-pitch LCD aperture in the original panel UVs, before any atlas mapping.

    The zero setting is ordinary image sampling. The macro shot slightly
    flattens each texel's centre and adds a soft gap between the pixels.
    The two cosine terms average to zero over a pixel. No subpixel primaries
    are simulated, so the white and grey regions stay neutral in motion.
    """
    tree = shader.id_data

    def add(kind, name, x, y):
        node = tree.nodes.new("ShaderNode" + kind)
        node.label = name
        node.location = x, y
        return node

    def wire(value, socket):
        if isinstance(value, (int, float, tuple)):
            socket.default_value = value
        else:
            tree.links.new(value, socket)

    def vector(op, name, x, y, a, b=None):
        node = add("VectorMath", name, x, y)
        node.operation = op
        wire(a, node.inputs[0])
        if b is not None:
            wire(b, node.inputs[1])
        return node.outputs[0]

    def scalar(op, name, x, y, a, b):
        node = add("Math", name, x, y)
        node.operation = op
        wire(a, node.inputs[0])
        wire(b, node.inputs[1])
        return node.outputs[0]

    panel = add("TexCoord", "Display face", -2470, 330).outputs["UV"]
    weight = add("Value", "LCD macro", -2470, -80).outputs[0]
    weight.default_value = 1
    phase = vector("MULTIPLY", "240 x 320 pixels", -2210, 340, panel, (tau * 240, tau * 320, 0))
    offset = vector("SINE", "Panel addresses", -2010, 340, phase)
    amp = vector("MULTIPLY", "Fill factor", -1820, 340, offset, (0.14 / 240, 0.14 / 320, 0))
    amt = vector("MULTIPLY", "Pixel response", -1620, 340, amp, weight)
    source = vector("ADD", "Pixel centres", -1420, 340, panel, amt)
    wire(source, texture.inputs["Vector"])
    texture.location = -750, 510

    def grid(uv, y):
        vec = vector("COSINE", "Pixel aperture", -1760, y, uv)
        node = add("VectorMath", "Panel gaps", -1525, y)
        node.operation = "DOT_PRODUCT"
        wire(vec, node.inputs[0])
        wire((0.89, 1.11, 0), node.inputs[1])
        return node.outputs["Value"]

    base = grid(phase, -100)
    fine = grid(vector("MULTIPLY", "Edge harmonic", -2010, -475, phase, (2, 2, 2)), -475)
    sharp = scalar("MULTIPLY", "Microstructure", -1310, -475, fine, 0.37)
    shape = scalar("ADD", "Aperture width", -1140, -135, base, sharp)
    damp = scalar("MULTIPLY", "Macro only", -950, -135, shape, weight)
    amount = scalar("MULTIPLY", "Lattice", -754, -135, damp, 0.068)
    light = scalar("SUBTRACT", "Unit mean", -548, -135, 1.0, amount)
    drive = vector("MULTIPLY", "Light from panel", -294, 110, texture.outputs["Color"], light)
    wire(drive, shader.inputs["Emission Color"])
    return weight, source
