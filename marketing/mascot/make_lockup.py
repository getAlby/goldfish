#!/usr/bin/env python3
"""The Goldfish lockup: the mark and the name on one line.

Writes, next to this file:
  goldfish-lockup.svg, goldfish-lockup-dark.svg   transparent, for light and for dark grounds
  goldfish-lockup-{white,ink,orange}.png          on a ground, with padding, for places that take no SVG

The mark's modules come from goldfish-mark.svg and the eyes from the icons, so nothing is
redrawn here. The name is lowercase Rethink Sans 700 as outlines, in the site header's
proportions (layout/layout.css: 40px mark, 10px gap, 22px name, -0.01em, centred).

  uv run --with fonttools --with uharfbuzz python make_lockup.py 'RethinkSans[wght].ttf'

The font is Google Fonts' variable file (github.com/google/fonts, ofl/rethinksans). The PNGs
need Chrome or Chromium (CHROME=... to pick one), like ../social/make.sh.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
ORANGE, INK, WHITE = "#FF7A2F", "#14222B", "#FFFFFF"

# The site header, in the mark's units: its 94-unit viewBox is 40px wide there.
U = 94 / 40
SIZE, GAP, TRACK = 22 * U, 10 * U, -0.01 * 22 * U
MARK_RIGHT, MARK_MIDDLE = 92, 25  # the mark's viewBox is -2 -2 94 54
PNG_PAD, PNG_SCALE = 14, 8        # units around the artwork, pixels per unit


def rects(name):
    return [r.strip() for r in re.findall(r"^\s*<rect [^>]*\bx=.*?/>\s*$", (HERE / name).read_text(), re.M)]


def name_outline(font_path):
    """The name's path and its bounds, placed after the mark."""
    font = instantiateVariableFont(TTFont(font_path), {"wght": 700})
    with tempfile.NamedTemporaryFile(suffix=".ttf") as f:
        font.save(f.name)
        shaper = hb.Font(hb.Face(Path(f.name).read_bytes()))
    k = SIZE / font["head"].unitsPerEm
    os2 = font["OS/2"]
    # a browser centres the line box, which puts the baseline here
    baseline = MARK_MIDDLE + (os2.sTypoAscender + os2.sTypoDescender) / 2 * k

    buf = hb.Buffer()
    buf.add_str("goldfish")
    buf.guess_segment_properties()
    # no "fi" ligature: browsers drop ligatures when letter-spacing is set, so the header has none
    hb.shape(shaper, buf, {"liga": False, "clig": False})

    glyphs, order = font.getGlyphSet(), font.getGlyphOrder()
    path = SVGPathPen(glyphs, ntos=lambda v: ("%.2f" % v).rstrip("0").rstrip("."))
    bounds = BoundsPen(glyphs)
    x = MARK_RIGHT + GAP
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        glyph = glyphs[order[info.codepoint]]
        place = (k, 0, 0, -k, x + pos.x_offset * k, baseline - pos.y_offset * k)
        glyph.draw(TransformPen(path, place))
        glyph.draw(TransformPen(bounds, place))
        x += pos.x_advance * k + TRACK
    return path.getCommands(), bounds.bounds


def art(modules, eye, name_fill, d):
    return "\n".join("  " + r for r in modules + eye) + '\n  <path fill="%s" d="%s"/>\n' % (name_fill, d)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    d, (_, top, right, bottom) = name_outline(sys.argv[1])
    mark = rects("goldfish-mark.svg")
    modules, eye = mark[:-3], mark[-3:]
    eye_on_ink = rects("goldfish-icon-dark.svg")[-3:]
    eye_on_orange = rects("goldfish-icon.svg")[-3:]
    white_modules = [m.replace(ORANGE, WHITE) for m in modules]

    # transparent, with the mark's own 2-unit margin
    y0 = min(-2, top - 2)
    box = (-2, round(y0, 2), round(right + 4, 2), round(max(52, bottom + 2) - y0, 2))
    height = 162
    width = round(height * box[2] / box[3])
    for file, ground, inner in (
        ("goldfish-lockup.svg", "light", art(modules, eye, INK, d)),
        ("goldfish-lockup-dark.svg", "dark", art(modules, eye_on_ink, WHITE, d)),
    ):
        (HERE / file).write_text(
            "<!-- Goldfish lockup for %s grounds: the mark (goldfish-mark.svg) and the name in lowercase"
            " Rethink Sans 700 as outlines, in the site header's proportions. Made by make_lockup.py. -->\n"
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%g %g %g %g" width="%d" height="%d"'
            ' role="img" aria-label="goldfish">\n%s</svg>\n' % (ground, *box, width, height, inner)
        )
        print(file)

    # on a ground: the artwork's own bounds plus the same padding on every side
    chrome = os.environ.get("CHROME") or next(
        (p for p in map(shutil.which, ("google-chrome", "chromium", "chromium-browser")) if p), None)
    if not chrome:
        sys.exit("No Chrome or Chromium for the PNGs: set CHROME=/path/to/chrome")
    box = (-PNG_PAD, min(0, top) - PNG_PAD, right + 2 * PNG_PAD, max(49, bottom) - min(0, top) + 2 * PNG_PAD)
    w, h = round(box[2] * PNG_SCALE), round(box[3] * PNG_SCALE)
    with tempfile.TemporaryDirectory() as tmp:
        for ground, colour, inner in (
            ("white", WHITE, art(modules, eye, INK, d)),
            ("ink", INK, art(modules, eye_on_ink, WHITE, d)),
            ("orange", ORANGE, art(white_modules, eye_on_orange, WHITE, d)),  # the app tile's colours
        ):
            page = Path(tmp) / (ground + ".html")
            page.write_text(
                '<body style="margin:0;background:%s"><svg xmlns="http://www.w3.org/2000/svg"'
                ' viewBox="%g %g %g %g" width="%d" height="%d" style="display:block">\n%s</svg></body>'
                % (colour, *box, w, h, inner)
            )
            out = HERE / ("goldfish-lockup-%s.png" % ground)
            subprocess.run(
                [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-sandbox",
                 "--window-size=%d,%d" % (w, h), "--screenshot=%s" % out, page.as_uri()],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            print(out.name, "%dx%d" % (w, h))


if __name__ == "__main__":
    main()
