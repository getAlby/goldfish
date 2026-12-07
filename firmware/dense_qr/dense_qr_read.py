#!/usr/bin/env python3
"""Measure how fast a webcam reads Goldfish's animated UR QR frames off the
board's screen, with the `denseqr` test firmware (src/denseqr) on the board.

The board is configured over USB serial (`c len frag ms_a ms_b side ecc bright`)
and reports each frame it draws; the webcam is read at 1280x720 MJPEG and every
frame decoded with zxing-cpp (Dove reads with rxing, a port of the same ZXing),
then fed to the bc-ur reference decoder vendored for the e2e tests.

Frames are decoded in memory and never written to disk. `--snap` saves only a
crop around a decoded QR code (for the results file), never the whole frame.

  uv run --with opencv-python-headless --with zxing-cpp==3.1.1 --with pyserial \
      dense_qr_read.py run --len 5800 --frag 91 --trials 3
  ... dense_qr_read.py sim --len 16384 --frag 30 --p 0.4
"""
import argparse
import json
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "e2e" / "vendor"))
from ur.fountain_encoder import FountainEncoder  # noqa: E402
from ur.fountain_decoder import FountainDecoder  # noqa: E402
from ur.ur_decoder import URDecoder  # noqa: E402

PART_RE = re.compile(r"^UR:CRYPTO-PSBT/(\d+)-(\d+)/", re.I)


def payload(n):
    """The firmware's payload: a 32-bit LCG seeded by the length."""
    x, out = n, bytearray(n)
    for i in range(n):
        x = (x * 1103515245 + 12345) & 0xFFFFFFFF
        out[i] = (x >> 16) & 0xFF
    return bytes(out)


def cbor_bytes(data):
    n = len(data)
    if n < 24:
        head = bytes([0x40 | n])
    elif n < 0x100:
        head = bytes([0x58, n])
    elif n < 0x10000:
        head = bytes([0x59]) + n.to_bytes(2, "big")
    else:
        head = bytes([0x5A]) + n.to_bytes(4, "big")
    return head + data


# ---------------------------------------------------------------- camera settings
def v4l(dev, *args):
    return subprocess.run(["v4l2-ctl", "-d", dev, *args], capture_output=True, text=True)


def cam_get(dev, ctl):
    return v4l(dev, "-C", ctl).stdout.split(":")[-1].strip()


class CamSettings:
    """qrcam's settings (fixed focus, manual exposure), put back on exit."""

    CTLS = ["focus_automatic_continuous", "focus_absolute", "auto_exposure",
            "exposure_time_absolute", "exposure_dynamic_framerate", "zoom_absolute"]

    def __init__(self, dev, focus, exposure, zoom):
        self.dev, self.focus, self.exposure, self.zoom = dev, focus, exposure, zoom

    def __enter__(self):
        self.old = {c: cam_get(self.dev, c) for c in self.CTLS}
        d = self.dev
        if self.focus is not None:
            v4l(d, "-c", "focus_automatic_continuous=0")
            v4l(d, "-c", f"focus_absolute={self.focus}")
        if self.exposure is not None:
            v4l(d, "-c", "auto_exposure=1", "-c", "exposure_dynamic_framerate=0")
            v4l(d, "-c", f"exposure_time_absolute={self.exposure}")
        v4l(d, "-c", f"zoom_absolute={self.zoom}")
        return self

    def verify(self):
        time.sleep(0.3)
        got = {c: cam_get(self.dev, c) for c in ("focus_absolute", "exposure_time_absolute")}
        print(f"camera: {got}", file=sys.stderr)
        if self.focus is not None and int(got["focus_absolute"]) != self.focus:
            raise RuntimeError(f"focus did not stick: {got}")

    def set_exposure(self, e):
        self.exposure = e
        v4l(self.dev, "-c", f"exposure_time_absolute={e}")

    def __exit__(self, *a):
        o, d = self.old, self.dev
        v4l(d, "-c", f"focus_absolute={o['focus_absolute']}", "-c",
            f"exposure_time_absolute={o['exposure_time_absolute']}", "-c", f"zoom_absolute={o['zoom_absolute']}")
        v4l(d, "-c", f"exposure_dynamic_framerate={o['exposure_dynamic_framerate']}")
        v4l(d, "-c", f"focus_automatic_continuous={o['focus_automatic_continuous']}")
        v4l(d, "-c", f"auto_exposure={o['auto_exposure']}")


# ---------------------------------------------------------------- board
class Board:
    def __init__(self, port):
        import serial
        self.s = serial.Serial(port, 115200, timeout=0.1)
        self.frames = []          # (seq, host time) of frames the board reports drawn
        self.cfg = None
        self.lock = threading.Lock()
        self.stop = False
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        buf = b""
        while not self.stop:
            buf += self.s.read(256)
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                f = line.decode(errors="replace").split()
                if len(f) >= 3 and f[0] == "GFD":
                    now = time.monotonic()
                    with self.lock:
                        if f[1] == "f":
                            self.frames.append((int(f[2]), now, int(f[4])))
                        elif f[1] == "cfg":
                            self.cfg = [int(x) for x in f[2:]]
                        elif f[1] == "err":
                            print("board:", line.decode(errors="replace"), file=sys.stderr)

    def configure(self, length, frag, ms_a, ms_b, side, ecc, bright):
        with self.lock:
            self.cfg = None
            self.frames = []
        self.s.write(f"c {length} {frag} {ms_a} {ms_b} {side} {ecc} {bright}\n".encode())
        t = time.monotonic()
        while time.monotonic() - t < 5:
            with self.lock:
                if self.cfg:
                    return self.cfg
            time.sleep(0.02)
        raise RuntimeError("board did not answer the config (is denseqr flashed, /dev/ttyACM0 there?)")


# ---------------------------------------------------------------- camera
class Camera:
    def __init__(self, dev, width, height):
        import cv2
        self.cv2 = cv2
        self.cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.size = (int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))

    def gray(self):
        ok, frame = self.cap.read()
        if not ok:
            return None
        return self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2GRAY)

    def close(self):
        self.cap.release()


SHARPEN = False


def decode(gray):
    import zxingcpp
    res = zxingcpp.read_barcodes(gray, formats=zxingcpp.BarcodeFormat.QRCode)
    if res or not SHARPEN:
        return res
    # nothing read: again, upscaled 2x with an unsharp mask, for modules the lens blurs
    import cv2
    big = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    big = cv2.addWeighted(big, 2.0, cv2.GaussianBlur(big, (0, 0), 3), -1.0, 0)
    return zxingcpp.read_barcodes(big, formats=zxingcpp.BarcodeFormat.QRCode)


def snap(cv2, gray, res, path):
    p = res.position
    xs = [p.top_left.x, p.top_right.x, p.bottom_left.x, p.bottom_right.x]
    ys = [p.top_left.y, p.top_right.y, p.bottom_left.y, p.bottom_right.y]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    m = int(0.15 * max(w, h))
    x0, y0 = max(0, min(xs) - m), max(0, min(ys) - m)
    cv2.imwrite(str(path), gray[y0:max(ys) + m, x0:max(xs) + m])


# ---------------------------------------------------------------- one trial
def trial(board, cam, args, count, delay, snap_path=None):
    expect = cbor_bytes(payload(args.len))
    dec = URDecoder()
    seen = set()
    cam_frames = decoded_frames = 0
    dec_ms = []
    time.sleep(delay)               # join the animation at some point, as a user would
    t0 = time.monotonic()
    with board.lock:
        first_seq = board.frames[-1][0] if board.frames else 0
    done_t = None
    snapped = snap_path is None
    while time.monotonic() - t0 < args.timeout:
        g = cam.gray()
        if g is None:
            continue
        cam_frames += 1
        td = time.monotonic()
        res = decode(g)
        dec_ms.append((time.monotonic() - td) * 1000)
        for r in res:
            m = PART_RE.match(r.text)
            if not m or int(m.group(2)) != count:
                continue
            decoded_frames += 1
            seq = int(m.group(1))
            if not snapped:
                snap(cam.cv2, g, r, snap_path)
                snapped = True
            if seq in seen:
                continue
            seen.add(seq)
            dec.receive_part(r.text.lower())
            if dec.is_complete():
                done_t = time.monotonic() - t0
                ok = dec.is_success() and dec.result_message().cbor == expect
                if not ok:
                    raise RuntimeError("decoded message does not match the payload")
                break
        if done_t is not None:
            break
    t1 = time.monotonic()
    with board.lock:
        shown = [f for f in board.frames if t0 <= f[1] <= t1]
        enc = [f[2] for f in board.frames]
    span = t1 - t0
    distinct = len(seen)
    return {
        "complete_s": round(done_t, 2) if done_t is not None else None,
        "measured_s": round(span, 2),
        "frames_shown": len(shown),
        "shown_fps": round(len(shown) / span, 2),
        "distinct_read": distinct,
        "read_fps": round(distinct / span, 2),
        "catch_rate": round(distinct / len(shown), 3) if shown else 0,
        "cam_fps": round(cam_frames / span, 1),
        "decode_ms_median": round(statistics.median(dec_ms), 1) if dec_ms else None,
        "board_encode_ms_max": max(enc) if enc else None,
        "start_seq": first_seq,
        "progress": round(dec.estimated_percent_complete(), 3),
    }


def cmd_run(args):
    board = Board(args.port)
    # The settings go on once the stream runs: set before it opens, they
    # didn't stick (the camera came up at its old focus and exposure).
    cam = Camera(args.dev, args.width, args.height)
    for _ in range(5):
        cam.gray()
    with CamSettings(args.dev, args.focus, args.exposure, args.zoom) as cs:
        cs.verify()
        try:
            for _ in range(10):     # let exposure settle
                cam.gray()
            cfg = board.configure(args.len, args.frag, args.ms[0], args.ms[1], args.side, args.ecc, args.bright)
            length, frag, count, modules, scale = cfg
            head = {"len": length, "frag": frag, "parts": count, "modules": modules, "px_per_module": scale,
                    "side": args.side, "ecc": args.ecc, "ms": args.ms, "bright": args.bright,
                    "focus": args.focus, "exposure": args.exposure, "zoom": args.zoom,
                    "cam": cam.size, "label": args.label}
            if modules == 0:
                print(json.dumps({**head, "error": "board could not encode (fragments > UR_MAX_FRAGMENTS?)"}))
                return
            rnd = random.Random(args.seed)
            for i in range(args.trials):
                snap_path = Path(args.snap) if (args.snap and i == 0) else None
                r = trial(board, cam, args, count, rnd.uniform(1.0, 4.0), snap_path)
                print(json.dumps({**head, "trial": i + 1, **r}), flush=True)
        finally:
            cam.close()
            board.stop = True


def cmd_live(args):
    """Prints decodes per second, to place the board in front of the camera."""
    # The settings go on once the stream runs: set before it opens, they
    # didn't stick (the camera came up at its old focus and exposure).
    cam = Camera(args.dev, args.width, args.height)
    for _ in range(5):
        cam.gray()
    with CamSettings(args.dev, args.focus, args.exposure, args.zoom) as cs:
        cs.verify()
        try:
            t, n, k = time.monotonic(), 0, 0
            end = t + args.timeout
            while time.monotonic() < end:
                g = cam.gray()
                if g is None:
                    continue
                k += 1
                n += len(decode(g))
                if time.monotonic() - t >= 1:
                    print(f"cam {k} fps, {n} QR decodes", flush=True)
                    t, n, k = time.monotonic(), 0, 0
        finally:
            cam.close()


def cmd_sim(args):
    """Frames shown until complete when each frame is caught with probability p
    (independent), with the bc-ur reference fountain coder, joining at a random part."""
    msg = cbor_bytes(payload(args.len))
    rnd = random.Random(1)
    msg = list(msg)
    enc = FountainEncoder(msg, args.frag)
    count = enc.seq_len()
    shown = []
    for _ in range(args.runs):
        start = rnd.randrange(0, 2 * count)
        e = FountainEncoder(msg, args.frag)
        for _ in range(start):
            e.next_part()
        d = FountainDecoder()
        n = 0
        while not d.is_complete():
            part = e.next_part()
            n += 1
            if rnd.random() < args.p:
                d.receive_part(part)
        shown.append(n)
    shown.sort()
    period = sum(args.ms) / 2000
    med = statistics.median(shown)
    print(json.dumps({"len": args.len, "frag": args.frag, "parts": count, "p": args.p,
                      "frames_median": med, "frames_p90": shown[int(0.9 * len(shown))],
                      "seconds_median": round(med * period, 1),
                      "seconds_p90": round(shown[int(0.9 * len(shown))] * period, 1)}))


def cmd_sweep(args):
    """Decodes per focus value (and exposure), in one open stream: finds the sharp focus for where the board is."""
    cam = Camera(args.dev, args.width, args.height)
    for _ in range(5):
        cam.gray()
    with CamSettings(args.dev, 250, args.exposure, args.zoom):
        try:
            for e in args.exposures:
                v4l(args.dev, "-c", f"exposure_time_absolute={e}")
                for f in range(args.fmin, args.fmax + 1, args.fstep):
                    v4l(args.dev, "-c", f"focus_absolute={f}")
                    t = time.monotonic()
                    while time.monotonic() - t < 0.4:   # the lens settles
                        cam.gray()
                    n = k = 0
                    while time.monotonic() - t < 0.4 + args.dwell:
                        g = cam.gray()
                        if g is None:
                            continue
                        k += 1
                        n += len(decode(g))
                    print(f"exp {e} focus {f}: {n}/{k}", flush=True)
        finally:
            cam.close()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "live"):
        p = sub.add_parser(name)
        p.add_argument("--dev", default="/dev/video0")
        p.add_argument("--width", type=int, default=1280)
        p.add_argument("--height", type=int, default=720)
        p.add_argument("--focus", type=int, default=250)
        p.add_argument("--exposure", type=int, default=200)
        p.add_argument("--zoom", type=int, default=100)
        p.add_argument("--timeout", type=float, default=120)
    r = sub.choices["run"]
    r.add_argument("--port", default="/dev/ttyACM0")
    r.add_argument("--len", type=int, default=5800)
    r.add_argument("--frag", type=int, default=91)
    r.add_argument("--ms", type=int, nargs=2, default=[250, 350])
    r.add_argument("--side", type=int, default=204)
    r.add_argument("--ecc", type=int, default=0)
    r.add_argument("--bright", type=int, default=100)
    r.add_argument("--trials", type=int, default=3)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--snap")
    r.add_argument("--label", default="")
    w = sub.add_parser("sweep")
    for a, d in (("--dev", "/dev/video0"),):
        w.add_argument(a, default=d)
    w.add_argument("--width", type=int, default=1920)
    w.add_argument("--height", type=int, default=1080)
    w.add_argument("--zoom", type=int, default=100)
    w.add_argument("--exposure", type=int, default=25)
    w.add_argument("--exposures", type=int, nargs="+", default=[25])
    w.add_argument("--fmin", type=int, default=0)
    w.add_argument("--fmax", type=int, default=250)
    w.add_argument("--fstep", type=int, default=10)
    w.add_argument("--dwell", type=float, default=1.0)
    s = sub.add_parser("sim")
    s.add_argument("--len", type=int, default=5800)
    s.add_argument("--frag", type=int, default=91)
    s.add_argument("--p", type=float, required=True)
    s.add_argument("--ms", type=int, nargs=2, default=[250, 350])
    s.add_argument("--runs", type=int, default=200)
    for p in sub.choices.values():
        p.add_argument("--sharpen", action="store_true")
    args = ap.parse_args()
    global SHARPEN
    SHARPEN = args.sharpen
    {"run": cmd_run, "live": cmd_live, "sim": cmd_sim, "sweep": cmd_sweep}[args.cmd](args)


if __name__ == "__main__":
    main()
