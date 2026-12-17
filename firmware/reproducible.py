#!/usr/bin/env python3
"""The reproducible board build, run inside the image firmware/Dockerfile makes.

  reproducible.py fetch <toolchain.sha256>   fetch the archives PlatformIO takes
                                             by URL, checked against that file
  reproducible.py build [<tag or commit>]    build the board firmware

build clones the checkout mounted at /src into /build, so only committed files
count (no line endings, owner or uncommitted change of the checkout can reach
the build), checks out the tag or commit given (default: the checkout's HEAD),
builds it as release.yml does and prints the SHA-256 of firmware.uf2. With a
directory mounted at /out, firmware.uf2 and SHA256SUMS are copied there.
See REPRODUCIBLE.md.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request

# PlatformIO's download cache, keyed by sha1 of the URL: PlatformIO installs a
# file it finds here instead of downloading it again.
DOWNLOADS = os.path.expanduser("~/.platformio/.cache/downloads")
IMAGE_REQUIREMENTS = "/opt/goldfish/platformio.txt"
SRC, BUILD, OUT = "/src", "/build", "/out"


def fail(msg):
    sys.exit("Error: " + msg)


def git(*args, cwd=BUILD):
    return subprocess.check_output(("git",) + args, cwd=cwd, text=True).strip()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pins(path):
    """The (sha256, url) lines of a toolchain.sha256."""
    out = []
    for line in open(path):
        if line.strip() and not line.startswith("#"):
            digest, url = line.split()
            out.append((digest, url))
    return out


def fetch(path):
    os.makedirs(DOWNLOADS, exist_ok=True)
    for digest, url in pins(path):
        file = os.path.join(DOWNLOADS, hashlib.sha1(url.encode()).hexdigest())
        if os.path.exists(file) and sha256(file) == digest:
            continue
        print("Fetching " + url, flush=True)
        with urllib.request.urlopen(url) as r, open(file + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        got = sha256(file + ".part")
        if got != digest:
            os.remove(file + ".part")
            fail("%s has SHA-256 %s, toolchain.sha256 says %s" % (url, got, digest))
        os.replace(file + ".part", file)


def build(ref):
    if not os.path.isdir(os.path.join(SRC, ".git")):
        fail("mount a git clone of the repository at /src (-v \"$PWD:/src:ro\"); "
             "a git worktree's .git points outside the mount")
    ref = ref or git("rev-parse", "HEAD", cwd=SRC)
    shutil.rmtree(BUILD, ignore_errors=True)
    subprocess.check_call(["git", "clone", "-q", "--no-hardlinks", "--no-checkout", SRC, BUILD])
    try:
        commit = git("rev-parse", "--verify", ref + "^{commit}")
    except subprocess.CalledProcessError:
        fail("no tag or commit %s in the checkout at /src (git fetch --tags?)" % ref)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "--detach", commit)

    # PlatformIO comes with the image, so it has to be the one this commit pins.
    reqs = os.path.join(BUILD, ".github/requirements/platformio.txt")
    if not os.path.exists(reqs) or open(reqs).read() != open(IMAGE_REQUIREMENTS).read():
        fail("%s pins another PlatformIO than this image: build the image from the "
             "same commit (docker build ... at %s)" % (ref, ref))

    fw = os.path.join(BUILD, "firmware")
    fetch(os.path.join(fw, "toolchain.sha256"))
    subprocess.check_call(["pio", "run", "-e", "rp2350_touch_lcd_2"], cwd=fw)

    # Every package PlatformIO fetched by URL has to be one checked above.
    checked = {url for _, url in pins(os.path.join(fw, "toolchain.sha256"))}
    for piopm in glob.glob(os.path.expanduser("~/.platformio/packages/*/.piopm")) + \
            glob.glob(os.path.join(fw, ".pio/libdeps/*/*/.piopm")):
        url = (json.load(open(piopm)).get("spec") or {}).get("uri") or ""
        if url.startswith("http") and ".git" not in url and url not in checked:
            fail("not in toolchain.sha256: " + url)

    version_h = open(os.path.join(fw, "include/version.h")).read()
    version = version_h.split('FW_VERSION "')[1].split('"')[0]
    tags = git("tag", "--points-at", commit, "--list", "v*").split()
    if tags and version not in tags:
        fail("the firmware shows %s, expected the tag %s" % (version, " or ".join(tags)))

    uf2 = os.path.join(fw, ".pio/build/rp2350_touch_lcd_2/firmware.uf2")
    digest = sha256(uf2)
    if os.path.isdir(OUT):
        shutil.copy(uf2, OUT)
        with open(os.path.join(OUT, "SHA256SUMS"), "w") as f:
            f.write("%s  firmware.uf2\n" % digest)
    print()
    print("Commit:   " + commit)
    print("Version:  " + version)
    print("SHA-256:  %s  firmware.uf2" % digest)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "fetch":
        fetch(sys.argv[2])
    elif len(sys.argv) in (2, 3) and sys.argv[1] == "build":
        build(sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        fail(__doc__)
