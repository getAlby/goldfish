"""Shoot the test cards (make_sheets.py) with the board's own camera, card by
card, under one light setup at a time, and score them.

The board runs the camdump test firmware (pio run -e camdump, flash its
firmware.uf2 by the BOOT drive). Each shot saves what the signer would see:
  <out>/still/<light>/<card>_<n>.png   240x180, what page_find works on
  <out>/zoom/<light>/<card>_<n>.png    480x360, the sharper picture strips are cut from
with a labels.json in each folder (the card's seed, the sensor's exposure and
gain), the format eval_pages.py reads.

Run from firmware/ (page_cli: handwriting/build.sh):
  uv run --with pyserial --with pillow python handwriting/capture.py --light desk-lamp
      Enter: shoot, or tap the board's screen;  s: skip card;  r: redo last;  q: quit
      --cards P01,P05,F02   only these;  --shots 2   shots per card
      --angles straight,rotated,tilted,far   one shot per angle and card, named in
                      the prompt and saved as "angle" (instead of --shots)
      --note pen=pencil   saved with every shot of this run (e.g. the pen used)
      --max-exp 868   let auto exposure go to 868 lines (40ms) instead of 217 (10ms),
                      in whole 10ms bands of 217 lines; saved as <light>-exp868, scored
                      apart. Going up only seems to work from a fresh boot (the sensor
                      starts near 868); lowering works any time.
      --sweep-focus 0,100,200,...   one card (the first of --cards), shot by itself at
                      each lens position after one Enter; prop board and card so
                      neither moves. Prints a sharpness per position; folders <light>-f<code>
  uv run --with pyserial --with pillow python handwriting/capture.py --score
      scores every light setup shot so far, still and zoom
  uv run --with pyserial python handwriting/capture.py --boot
      reboots the board to its BOOT drive, to flash the signer back
"""
import argparse
import glob
import json
import os
import select
import subprocess
import sys
import time

import serial
from PIL import Image, ImageChops, ImageFilter, ImageStat

HERE = os.path.dirname(os.path.abspath(__file__))


def find_port():
    ports = sorted(glob.glob("/dev/ttyACM*"))
    if not ports:
        raise SystemExit("no /dev/ttyACM*: is camdump flashed and the board plugged in?")
    return ports[0]


def drain(ser):
    """Read away what a shot nobody listened to left behind. Reading, not
    reset_input_buffer: only a read lets the stalled USB link move again."""
    t = ser.timeout
    ser.timeout = 0.3
    while ser.read(1 << 16):
        pass
    ser.timeout = t


def read_shot(ser):
    """One shot from the board: {'still': Image, 'zoom': Image, 'exp', 'gain', 'error'}."""
    shot = {}
    while True:
        line = ser.readline().decode(errors="replace").strip()
        if not line:
            raise SystemExit("the board stopped answering")
        if not line.startswith("GFD "):
            continue
        f = line.split()
        if f[1] in ("still", "zoom"):
            w, h = int(f[2]), int(f[3])
            data = ser.read(w * h)
            if len(data) != w * h:
                raise SystemExit(f"short {f[1]} picture: {len(data)} of {w * h} bytes")
            shot[f[1]] = Image.frombytes("L", (w, h), data)
            for kv in f[4:]:
                k, v = kv.split("=")
                shot[k] = int(v)
        elif f[1] == "done":
            shot["error"] = line.split("error=", 1)[1] if "error=" in line else None
            return shot


def save(out, light, cid, n, shot, seed, extra=None):
    for kind in ("still", "zoom"):
        d = os.path.join(out, kind, light)
        os.makedirs(d, exist_ok=True)
        name = f"{cid}_{n}.png"
        shot[kind].save(os.path.join(d, name))
        lp = os.path.join(d, "labels.json")
        labels = json.load(open(lp)) if os.path.exists(lp) else []
        labels = [e for e in labels if e["file"] != name]
        labels.append({"file": name, "seed": seed, "exp": shot.get("exp"), "gain": shot.get("gain"),
                       "max_exp": shot.get("max_exp"), **(extra or {}),
                       "mean": round(ImageStat.Stat(shot["still"]).mean[0])})
        json.dump(sorted(labels, key=lambda e: e["file"]), open(lp, "w"), indent=1)


def score(out):
    cli = os.path.join(HERE, "out", "page_cli")
    if not os.path.exists(cli):
        subprocess.run([os.path.join(HERE, "build.sh")], check=True)
    for kind, side in (("still", 240), ("zoom", 480)):
        dirs = sorted(glob.glob(os.path.join(out, kind, "*")))
        if not dirs:
            continue
        print(f"\n== {kind} ({side} px): one line per light setup", flush=True)
        subprocess.run([sys.executable, os.path.join(HERE, "eval_pages.py"), *dirs, "--side", str(side)])


def moved(shot):
    """Mean difference between the still and the sharper picture shrunk to its size:
    ~5 when nothing moved, far more when the card moved between them (the
    sharper picture's strips come from later frames)."""
    z = shot["zoom"].resize(shot["still"].size, Image.BOX)
    return ImageStat.Stat(ImageChops.difference(shot["still"], z)).mean[0]


def sharpness(im):
    """Variance of the Laplacian: higher is sharper (same card, same light)."""
    lap = im.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], 1, 128))
    return ImageStat.Stat(lap).var[0]


def sweep(ser, args, key, cid, light):
    codes = [int(c) for c in args.sweep_focus.split(",")]
    ser.write(f"id {cid} focus sweep\n".encode())
    input(f"{cid}: prop the board and card so neither moves, then Enter to start the sweep ")
    rows = []
    for code in codes:
        ser.write(f"f {code}\n".encode())
        time.sleep(0.8)   # the lens settles, auto exposure catches up
        drain(ser)
        ser.write(b"c\n")
        shot = read_shot(ser)
        if "still" not in shot:
            print(f"  focus {code}: no picture ({shot['error']})")
            continue
        save(args.out, f"{light}-f{code:04d}", cid, 1, shot, key[cid]["seed"])
        rows.append((code, sharpness(shot["zoom"]), shot.get("gain", 0) / 16))
        print(f"  focus {code:4d}: sharpness {rows[-1][1]:7.1f}  gain {rows[-1][2]:.1f}x", flush=True)
    best = max(rows, key=lambda r: r[1])
    print(f"sharpest: focus {best[0]} (the signer uses 400)")
    ser.write(b"id done\n")
    score(args.out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=os.path.join(HERE, "data", "sheets", "key.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "data", "board"))
    ap.add_argument("--light", help="name of this light setup, e.g. daylight, desk-lamp, dim, side-shadow, glare")
    ap.add_argument("--cards", help="comma-separated ids (default: all in the key)")
    ap.add_argument("--shots", type=int, default=1)
    ap.add_argument("--angles", help="comma-separated: one shot per angle and card, e.g. straight,rotated,tilted,far")
    ap.add_argument("--note", help="key=value saved with every shot, e.g. pen=pencil")
    ap.add_argument("--max-exp", type=int, help="longest exposure in lines, whole bands of 217 (10ms), at most 868")
    ap.add_argument("--sweep-focus", help="comma-separated lens positions, 0..1023")
    ap.add_argument("--port")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--boot", action="store_true")
    args = ap.parse_args()

    if args.score:
        return score(args.out)
    ser = serial.Serial(args.port or find_port(), 115200, timeout=5)
    if args.boot:
        ser.write(b"b\n")
        print("rebooting to the BOOT drive: copy the signer's firmware.uf2 onto it")
        return
    if not args.light:
        raise SystemExit("--light <name>: one folder per light setup, so each is scored apart")
    key = json.load(open(args.key))
    cards = args.cards.split(",") if args.cards else list(key)
    drain(ser)
    light = args.light
    # always set: camdump keeps the last run's limit until it restarts
    ser.write(f"e {args.max_exp or 217}\n".encode())
    if args.max_exp:
        light = f"{light}-exp{args.max_exp}"

    if args.sweep_focus:
        return sweep(ser, args, key, cards[0], light)

    angles = args.angles.split(",") if args.angles else None
    shots = len(angles) if angles else args.shots
    extra = dict([args.note.split("=", 1)]) if args.note else {}
    i, n, last = 0, 1, None
    while i < len(cards):
        cid = cards[i]
        how = f" {angles[n - 1].upper()}" if angles else ""
        ser.write(f"id {cid} {n}/{shots}{how}  {light}\n".encode())
        print(f"{cid} shot {n}/{shots}{how} [{light}]: hold the card under the camera, Enter or tap to shoot ",
              end="", flush=True)
        r, _, _ = select.select([sys.stdin, ser], [], [])
        cmd = ""
        if sys.stdin in r:
            cmd = sys.stdin.readline().strip().lower()
            if cmd == "q":
                break
            if cmd == "s":
                i, n = i + 1, 1
                continue
            if cmd == "r" and last:
                i, n = last
                print(f"redo {cards[i]} shot {n}")
                continue
            drain(ser)   # leftovers of a shot nobody read
            ser.write(b"c\n")
        else:
            print()   # tapped on the board
        shot = read_shot(ser)
        if "still" not in shot:
            print(f"  no picture: {shot['error']}, try again")
            continue
        save(args.out, light, cid, n, shot, key[cid]["seed"], dict(extra, **({"angle": angles[n - 1]} if angles else {})))
        print(f"  saved (exp {shot.get('exp')}, gain {shot.get('gain', 0) / 16:.1f}x)" +
              (f", zoom failed: {shot['error']}" if shot["error"] else ""))
        if moved(shot) > 15:
            print(f"  MOVED during the shot (difference {moved(shot):.0f}): hold still until 'saved', r to redo")
        last = (i, n)
        n += 1
        if n > shots:
            i, n = i + 1, 1
    ser.write(b"id done\n")
    score(args.out)


if __name__ == "__main__":
    main()
