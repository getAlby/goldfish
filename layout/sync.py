#!/usr/bin/env python3
"""Copies the site's shared nav, footer and their CSS into every page.

Each page stays one plain static file (cards/ must make no requests), so the shared
parts are written into it between markers:

  <!-- layout:header --> ... <!-- /layout:header -->
  <!-- layout:footer --> ... <!-- /layout:footer -->
  /* layout:css */ ... /* /layout:css */        (inside the page's <style>)

Edit layout/header.html, footer.html or layout.css (or PAGES below), then run
`python3 layout/sync.py`. `--check` only reports pages that are out of date (CI runs it).
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LAYOUT = ROOT / "layout"

NOTE = "Goldfish is open source. Early, and not for real funds yet."

# page -> where it is in the nav ("here"), and the footer's note
PAGES = {
    "landing":   dict(root="", here=None, note=NOTE),
    "changelog": dict(here="changelog", note=NOTE),
    "wallet":    dict(here="wallet", note="Dove is an early preview, not for real funds yet."),
    "parts":     dict(here=None, note=NOTE),
    "flasher":   dict(here=None, note="The firmware is copied from this page to the board. Nothing is uploaded."),
    "assemble":  dict(here=None, note=NOTE),
    "cards":     dict(here=None, note="This page sends nothing anywhere. Save it and print offline."),
    "start":     dict(here=None, note=NOTE),
    "metal":     dict(here=None, note=NOTE),
}


def nav_links(root, here):
    lines = []
    if here != "changelog":   # the changelog page is "What's new"
        lines.append(f'    <a class="thought" href="{root}changelog/"><i></i><i></i><span>What\'s new?</span></a>')
    lines.append(f'    <a class="link wide" href="{root}#how">How it works</a>')
    lines.append(f'    <a class="link wide" href="{root}#build">Build one</a>')
    if here == "wallet":
        lines.append('    <a class="link wide here" href="./" aria-current="page">Wallet</a>')
    else:
        lines.append(f'    <a class="link wide" href="{root}wallet/">Wallet</a>')
    lines.append(f'    <a class="link try" href="{root}#plug">Try it</a>')
    return "\n".join(lines)


def render(page, cfg):
    root = cfg.get("root", "../")
    header = (LAYOUT / "header.html").read_text().strip()
    header = header.replace("{{brand_href}}", root or "#").replace("{{links}}", nav_links(root, cfg["here"]))
    footer = (LAYOUT / "footer.html").read_text().strip()
    footer = footer.replace("{{root}}", root).replace("{{note}}", cfg["note"])
    css = (LAYOUT / "layout.css").read_text().rstrip()
    return {
        r"<!-- layout:header -->": (header, "<!-- /layout:header -->"),
        r"<!-- layout:footer -->": (footer, "<!-- /layout:footer -->"),
        r"/* layout:css */": (css, "  /* /layout:css */"),
    }


def sync(text, parts, page):
    for start, (body, end) in parts.items():
        pattern = re.compile(re.escape(start) + r".*?" + re.escape(end.strip()), re.S)
        if len(pattern.findall(text)) != 1:
            sys.exit(f"{page}/index.html: needs exactly one {start} … {end}")
        text = pattern.sub(lambda _: f"{start}\n{body}\n{end}", text)
    return text


def main():
    check = "--check" in sys.argv
    stale = []
    for page, cfg in PAGES.items():
        path = ROOT / page / "index.html"
        old = path.read_text()
        new = sync(old, render(page, cfg), page)
        if new != old:
            stale.append(page)
            if not check:
                path.write_text(new)
    if check and stale:
        sys.exit("Out of date, run python3 layout/sync.py: " + ", ".join(stale))
    print("Updated: " + ", ".join(stale) if stale else "Up to date")


if __name__ == "__main__":
    main()
