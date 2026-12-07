//! Webcam QR reader (Linux, V4L2). Capture happens in Rust, not in the
//! webview: WebKitGTK's getUserMedia is unreliable.
//!
//! Frames come as MJPEG at 1280x720 where the camera offers it (most only
//! give 640x480 uncompressed), else as YUYV at 640x480; either way only the
//! grey image is kept. More pixels on each of the QR's modules lets the
//! camera stand further back, where a fixed-focus webcam is sharp. The
//! decoder is rxing, a port of ZXing (what Sparrow reads QRs with): it reads
//! codes of 1.5 to 2 pixels a module and blurred ones that rqrr, which needs
//! about 3 and a sharp picture, sees but can't read. rqrr is kept to outline
//! a code ZXing couldn't read, so the preview shows it was seen.
//!
//! Reading Goldfish's screen (`Camera::start` with `screen`), the camera is
//! set for a close, bright screen where it lets us: autofocus off and the
//! focus stepped until codes read (`FocusSearch`), exposure low and fixed.
//! A big signed PSBT comes in 256-byte frames, a 69-module code at 2 screen
//! pixels a module, which a webcam only reads held still a few centimetres
//! away at the right focus, and with the screen's white not bloomed over the
//! modules (`firmware/docs/dense-qr-test.md`). The camera's own settings are
//! put back when scanning stops.

use std::collections::HashSet;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread::JoinHandle;
use std::time::Duration;

use v4l::buffer::Type;
use v4l::control::{Control, Value};
use v4l::io::traits::CaptureStream;
use v4l::prelude::*;
use v4l::video::Capture;
use v4l::FourCC;

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use rxing::multi::MultipleBarcodeReader;
use rxing::{BarcodeFormat, BinaryBitmap, DecodeHints, Luma8Source, Point, Reader};
use serde::Serialize;
use zune_jpeg::zune_core::{bytestream::ZCursor, colorspace::ColorSpace, options::DecoderOptions};
use zune_jpeg::JpegDecoder;

use crate::Res;

/// What the page shows of the camera: a 320x240 grey frame (base64, one byte
/// a pixel; the middle 4:3 of a wider frame) and the outline of each QR code
/// found in it, `read` once its content was decoded.
#[derive(Serialize, Clone)]
pub struct Preview {
    pub width: usize,
    pub height: usize,
    pub grey: String,
    pub codes: Vec<Outline>,
}

#[derive(Serialize, Clone)]
pub struct Outline {
    pub corners: [(i32, i32); 4],
    pub read: bool,
}

/// About 10 previews a second: enough to aim the camera by, and cheap.
const PREVIEW_EVERY: std::time::Duration = std::time::Duration::from_millis(100);
const PREVIEW_W: usize = 320;
const PREVIEW_H: usize = 240;
/// After this long with no new code, the codes read so far are forgotten
/// and read again: the page may have dropped them (parts of another
/// backup sheet came in between, or one was turned away).
const FORGET_AFTER: std::time::Duration = std::time::Duration::from_secs(1);

const MJPG: FourCC = FourCC { repr: *b"MJPG" };
const YUYV: FourCC = FourCC { repr: *b"YUYV" };

/// What a person can do about a camera that won't open.
fn camera_error(device: &str, e: &std::io::Error) -> String {
    match e.raw_os_error() {
        Some(16) => "The camera is in use by another app. Close that app and try again.".into(),
        Some(2) | Some(19) => format!("No camera at {device}. Plug one in, or set GOLDFISH_CAMERA to another device."),
        Some(13) => format!("No permission to use {device}. Add your user to the video group and log in again."),
        _ => format!("The camera at {device} didn't open ({e})."),
    }
}

/// MJPEG at 1280x720 if the camera gives it, else YUYV at 640x480.
fn open(device: &str) -> std::io::Result<(Device, v4l::Format)> {
    let dev = Device::with_path(device)?;
    let mut fmt = dev.format()?;
    fmt.width = 1280;
    fmt.height = 720;
    fmt.fourcc = MJPG;
    if let Ok(got) = dev.set_format(&fmt) {
        if got.fourcc == MJPG && got.width >= 1280 {
            return Ok((dev, got));
        }
    }
    fmt.width = 640;
    fmt.height = 480;
    fmt.fourcc = YUYV;
    let got = dev.set_format(&fmt)?;
    Ok((dev, got))
}

/// The grey image of a YUYV frame: every other byte.
fn yuyv_grey(buf: &[u8], stride: usize, w: usize, h: usize, out: &mut [u8]) -> bool {
    if buf.len() < h * stride {
        return false;
    }
    for y in 0..h {
        let row = &buf[y * stride..];
        for x in 0..w {
            out[y * w + x] = row[2 * x];
        }
    }
    true
}

/// An APP0 segment marking a frame as AVI1 MJPEG: zune-jpeg then fills in
/// the standard Huffman tables that webcams leave out, but only with it, and
/// not every webcam sends one. Tables a frame does carry are kept.
const AVI1: [u8; 9] = [0xFF, 0xE0, 0x00, 0x07, b'A', b'V', b'I', b'1', 0];

/// The grey image of an MJPEG frame, `jpeg` the buffer it is copied into
/// with the AVI1 marker after its start. False for a damaged frame or one of
/// another size.
pub fn jpeg_grey(data: &[u8], w: usize, h: usize, jpeg: &mut Vec<u8>, out: &mut [u8]) -> bool {
    if data.len() < 2 || data[..2] != [0xFF, 0xD8] {
        return false;
    }
    jpeg.clear();
    jpeg.extend_from_slice(&data[..2]);
    jpeg.extend_from_slice(&AVI1);
    jpeg.extend_from_slice(&data[2..]);
    let options = DecoderOptions::default().jpeg_set_out_colorspace(ColorSpace::Luma);
    let mut d = JpegDecoder::new_with_options(ZCursor::new(&jpeg[..]), options);
    if d.decode_headers().is_err() || d.dimensions() != Some((w, h)) {
        return false;
    }
    d.output_buffer_size() == Some(w * h) && d.decode_into(out).is_ok()
}

/// The QR codes read in one grey frame: the text of one not yet `seen`, if
/// any (with several in view, each in turn over successive frames), and outlines for the preview (`outline`: also where rqrr sees a
/// code that didn't read).
pub fn read_frame(grey: &[u8], w: usize, h: usize, seen: &HashSet<String>, outline: bool) -> (Option<String>, Vec<Outline>) {
    let mut codes = vec![];
    let mut found = None;
    if let Ok(source) = Luma8Source::new_with_slice(grey, w as u32, h as u32) {
        let mut bitmap = BinaryBitmap::new(rxing::common::HybridBinarizer::new(source));
        let hints = DecodeHints {
            TryHarder: Some(true),
            PossibleFormats: Some([BarcodeFormat::QR_CODE].into()),
            ..Default::default()
        };
        if let Ok(r) = rxing::qrcode::QRCodeReader.decode_with_hints(&mut bitmap, &hints) {
            codes.push(zxing_outline(r.getPoints()));
            if !seen.contains(r.getText()) {
                found = Some(r.getText().to_string());
            } else if let Ok(all) = rxing::multi::qrcode::QRCodeMultiReader::new().decode_multiple_with_hints(&mut bitmap, &hints) {
                // A code read before: with several in view (the backup
                // sheet's descriptor in parts), the others.
                for r in all.iter().filter(|r| !seen.contains(r.getText())) {
                    codes.push(zxing_outline(r.getPoints()));
                    found.get_or_insert_with(|| r.getText().to_string());
                }
            }
        }
    }
    if codes.is_empty() && outline {
        let mut img = rqrr::PreparedImage::prepare_from_greyscale(w, h, |x, y| grey[y * w + x]);
        for grid in img.detect_grids() {
            let decoded = grid.decode().ok().map(|(_, text)| text);
            codes.push(Outline { corners: grid.bounds.map(|p| (p.x, p.y)), read: decoded.is_some() });
            if let Some(text) = decoded {
                if !seen.contains(&text) && found.is_none() {
                    found = Some(text);
                }
            }
        }
    }
    (found, codes)
}

/// ZXing gives the centres of the three finder patterns (bottom left, top
/// left, top right, then maybe an alignment pattern): the fourth corner
/// completes the parallelogram, and the outline is grown a little past the
/// centres towards the code's edge.
fn zxing_outline(p: &[Point]) -> Outline {
    let [bl, tl, tr] = match p {
        [bl, tl, tr, ..] => [*bl, *tl, *tr],
        _ => return Outline { corners: [(0, 0); 4], read: true },
    };
    let br = Point { x: tr.x + bl.x - tl.x, y: tr.y + bl.y - tl.y };
    let (cx, cy) = ((tl.x + br.x) / 2.0, (tl.y + br.y) / 2.0);
    let grow = |q: Point| ((cx + (q.x - cx) * 1.25) as i32, (cy + (q.y - cy) * 1.25) as i32);
    Outline { corners: [grow(tl), grow(tr), grow(br), grow(bl)], read: true }
}

/// The middle 4:3 of the frame at PREVIEW_W x PREVIEW_H, with the outlines
/// moved onto it.
fn preview(grey: &[u8], w: usize, h: usize, codes: Vec<Outline>) -> Preview {
    let cw = (h * 4 / 3).min(w);
    let x0 = (w - cw) / 2;
    let mut out = Vec::with_capacity(PREVIEW_W * PREVIEW_H);
    for y in 0..PREVIEW_H {
        let row = &grey[(y * h / PREVIEW_H) * w + x0..];
        out.extend((0..PREVIEW_W).map(|x| row[x * cw / PREVIEW_W]));
    }
    let to_preview = |(x, y): (i32, i32)| {
        ((x - x0 as i32) * PREVIEW_W as i32 / cw as i32, y * PREVIEW_H as i32 / h as i32)
    };
    let codes = codes
        .into_iter()
        .map(|c| Outline { corners: c.corners.map(to_preview), read: c.read })
        .collect();
    Preview { width: PREVIEW_W, height: PREVIEW_H, grey: B64.encode(out), codes }
}

const FOCUS_AUTO: u32 = 0x009a_090c; // V4L2_CID_FOCUS_AUTO
const FOCUS_ABSOLUTE: u32 = 0x009a_090a; // V4L2_CID_FOCUS_ABSOLUTE
const EXPOSURE_AUTO: u32 = 0x009a_0901; // V4L2_CID_EXPOSURE_AUTO (menu)
const EXPOSURE_ABSOLUTE: u32 = 0x009a_0902; // V4L2_CID_EXPOSURE_ABSOLUTE, 100 µs units
const EXPOSURE_AUTO_PRIORITY: u32 = 0x009a_0903; // lets auto exposure drop the frame rate
const EXPOSURE_MANUAL: i64 = 1;
/// 2 ms: a screen is a light. On a C920 at 4.5 ms or more its white blooms
/// over 2-pixel modules and nothing reads; 1.5 to 3 ms reads.
const SCREEN_EXPOSURE: i64 = 20;

/// A focus range as the camera gives it: higher is usually closer.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FocusRange {
    pub min: i64,
    pub max: i64,
    pub step: i64,
}

/// Steps the lens through its range until codes read, then climbs to where
/// the most frames read, and stays there while they do. Fed every frame
/// with whether a code was read in it (new or not); answers the focus to
/// set when it is time to move. The first focus that reads at all is often
/// at the edge of the sharp range, where few frames do (seen: 1 in 10 at
/// one focus, half at the next).
pub struct FocusSearch {
    range: FocusRange,
    order: Vec<i64>,
    at: usize,
    moved: Duration,
    read: Option<Duration>,
    climb: Option<Climb>,
    /// While holding: when the current count of frames started.
    window: Duration,
    /// Frames seen and read since the lens settled at this focus.
    frames: u32,
    reads: u32,
}

/// Neighbours of the focus that first read, in half steps: each judged by
/// the share of frames that read.
struct Climb {
    step: i64,
    dir: i64,
    tried: Vec<(i64, f32)>,
    turned: bool,
    done: bool,
    /// Once done: the best share of frames that read here, to notice the
    /// board moving (0 until measured, for the last scan's focus).
    held: f32,
}

/// The lens moving and the frames already queued: not judged until this has passed.
const FOCUS_SETTLE: Duration = Duration::from_millis(300);
/// Then this long without a read at one focus moves on: a couple of the
/// board's frames.
const FOCUS_DWELL: Duration = Duration::from_millis(450);
/// While climbing, each focus is judged over this long.
const FOCUS_JUDGE: Duration = Duration::from_millis(600);
/// Where codes read, this long without one starts the search again (the
/// board moved, or went away).
const FOCUS_LOST: Duration = Duration::from_millis(1500);
/// Frames a focus is sent on before giving up on the camera taking it.
const FOCUS_TRIES: u32 = 5;

impl FocusSearch {
    /// Starts a third of the way into the range from its far end (a C920's
    /// focus for the board 6 cm away is 85 of 0 to 250), then alternates
    /// outward from there, in steps of about a sixteenth of the range: at
    /// one distance a C920 reads 2-pixel modules over about 20 of its 250.
    /// `known`: the best focus of the last scan, where this one starts; if
    /// codes read there it stays without climbing.
    pub fn new(r: FocusRange, now: Duration, known: Option<i64>) -> FocusSearch {
        let start = known.unwrap_or(r.min + (r.max - r.min) * 34 / 100);
        let climb = known.map(|_| Climb { step: Self::climb_step(r), dir: 1, tried: vec![], turned: true, done: true, held: 0.0 });
        FocusSearch {
            range: r,
            order: Self::outward(r, start),
            at: 0,
            moved: now,
            read: None,
            climb,
            window: now + FOCUS_SETTLE,
            frames: 0,
            reads: 0,
        }
    }

    /// Where it holds after a climb, to start the next scan from.
    pub fn found(&self) -> Option<i64> {
        self.climb.as_ref().filter(|c| c.done && self.read.is_some()).map(|_| self.focus())
    }

    fn sweep_step(r: FocusRange) -> i64 {
        let unit = r.step.max(1);
        (((r.max - r.min) / 16 + unit / 2) / unit * unit).max(unit)
    }

    /// Half a sweep step, on the camera's own grid: 10 on a C920.
    fn climb_step(r: FocusRange) -> i64 {
        let unit = r.step.max(1);
        (Self::sweep_step(r) / 2 + unit - 1) / unit * unit
    }

    fn outward(r: FocusRange, centre: i64) -> Vec<i64> {
        let unit = r.step.max(1);
        let step = Self::sweep_step(r);
        let snap = |v: i64| r.min + (v - r.min + unit / 2) / unit * unit;
        let centre = snap(centre.clamp(r.min, r.max));
        let mut order = vec![centre];
        for k in 1.. {
            let (up, down) = (centre + k * step, centre - k * step);
            if up > r.max && down < r.min {
                break;
            }
            if up <= r.max {
                order.push(up);
            }
            if down >= r.min {
                order.push(down);
            }
        }
        order
    }

    /// The focus set now.
    pub fn focus(&self) -> i64 {
        self.order[self.at]
    }

    /// Called with each frame: `read` if a code decoded in it. Some(focus)
    /// when the lens should move there now.
    pub fn frame(&mut self, now: Duration, read: bool) -> Option<i64> {
        if now < self.moved + FOCUS_SETTLE {
            return None;
        }
        self.frames += 1;
        if read {
            self.reads += 1;
            self.read = Some(now);
        }
        if let Some(c) = &mut self.climb {
            if c.done {
                // holding the best (or the last scan's, not read yet): lost,
                // search again outward from here
                let since = self.read.unwrap_or(self.moved + FOCUS_SETTLE);
                if now >= since + FOCUS_LOST {
                    self.climb = None;
                    self.read = None;
                    self.order = Self::outward(self.range, self.focus());
                    self.at = 0;
                    return self.go(now, None);
                }
                // still reading, but far fewer frames than here at best (the
                // board moved a little): climb again from here
                if now >= self.window + FOCUS_JUDGE {
                    let share = self.reads as f32 / self.frames as f32;
                    self.frames = 0;
                    self.reads = 0;
                    self.window = now;
                    if c.held > 0.0 && share < c.held / 2.0 {
                        self.climb = Some(Climb { step: c.step, dir: 1, tried: vec![], turned: false, done: false, held: 0.0 });
                        self.moved = now - FOCUS_SETTLE;
                    } else {
                        c.held = c.held.max(share);
                    }
                }
                return None;
            }
            if now < self.moved + FOCUS_SETTLE + FOCUS_JUDGE {
                return None;
            }
            let share = self.reads as f32 / self.frames as f32;
            return self.climb_next(now, share);
        }
        if self.read.is_some() {
            // the first read: judge here, then the neighbours
            let step = Self::climb_step(self.range);
            self.climb = Some(Climb { step, dir: 1, tried: vec![], turned: false, done: false, held: 0.0 });
            self.frames = 1;
            self.reads = 1;
            self.moved = now - FOCUS_SETTLE;
            return None;
        }
        if now >= self.moved + FOCUS_SETTLE + FOCUS_DWELL {
            self.at = (self.at + 1) % self.order.len();
            return self.go(now, None);
        }
        None
    }

    fn climb_next(&mut self, now: Duration, share: f32) -> Option<i64> {
        let (here, r) = (self.focus(), self.range);
        let c = self.climb.as_mut()?;
        c.tried.push((here, share));
        let best = c.tried.iter().copied().fold(c.tried[0], |b, t| if t.1 > b.1 { t } else { b });
        let untried = |f: i64, c: &Climb| (r.min..=r.max).contains(&f) && !c.tried.iter().any(|t| t.0 == f);
        // keep going while it gets better, then try the other side once
        let ahead = here + c.dir * c.step;
        let next = if best.0 == here && untried(ahead, c) {
            Some(ahead)
        } else if !c.turned {
            c.turned = true;
            c.dir = -c.dir;
            let f = c.tried[0].0 + c.dir * c.step;
            untried(f, c).then_some(f)
        } else {
            None
        };
        if next.is_none() {
            c.done = true;
            c.held = best.1;
        }
        self.go(now, Some(next.unwrap_or(best.0)))
    }

    /// Moves to `to` (or the sweep's current entry), restarting the count.
    fn go(&mut self, now: Duration, to: Option<i64>) -> Option<i64> {
        if let Some(f) = to {
            self.order[self.at] = f;
        }
        self.moved = now;
        self.window = now + FOCUS_SETTLE;
        self.frames = 0;
        self.reads = 0;
        if self.climb.as_ref().is_some_and(|c| c.done) {
            self.read = Some(now);
        }
        Some(self.focus())
    }
}

/// The focus the last screen scan settled on, for the next one: the board
/// is usually held at the same distance.
static KNOWN_FOCUS: std::sync::Mutex<Option<i64>> = std::sync::Mutex::new(None);

/// The camera's settings before `screen_settings` changed them, to put back.
struct Saved(Vec<Control>);

fn get(dev: &Device, id: u32) -> Option<Value> {
    dev.control(id).ok().map(|c| c.value)
}

fn set(dev: &Device, id: u32, value: Value) -> bool {
    dev.set_control(Control { id, value }).is_ok()
}

/// Autofocus off and manual exposure at SCREEN_EXPOSURE, on a camera that
/// has a manual focus (else nothing changes, as before). Done once the
/// stream runs: set before, a C920 didn't keep them. Each set is its own
/// call: a focus sent along with autofocus off is refused.
fn screen_settings(dev: &Device) -> Option<(Saved, FocusRange)> {
    let controls = dev.query_controls().ok()?;
    let focus = controls.iter().find(|c| c.id == FOCUS_ABSOLUTE)?;
    let range = FocusRange { min: focus.minimum, max: focus.maximum, step: focus.step.max(1) as i64 };
    let ids = [FOCUS_AUTO, EXPOSURE_AUTO, EXPOSURE_AUTO_PRIORITY, FOCUS_ABSOLUTE, EXPOSURE_ABSOLUTE];
    let saved = Saved(
        ids.iter()
            .filter(|id| controls.iter().any(|c| c.id == **id))
            .filter_map(|&id| Some(Control { id, value: get(dev, id)? }))
            .collect(),
    );
    set(dev, FOCUS_AUTO, Value::Boolean(false));
    if let Some(e) = controls.iter().find(|c| c.id == EXPOSURE_ABSOLUTE) {
        set(dev, EXPOSURE_AUTO, Value::Integer(EXPOSURE_MANUAL));
        set(dev, EXPOSURE_AUTO_PRIORITY, Value::Boolean(false));
        set(dev, EXPOSURE_ABSOLUTE, Value::Integer(SCREEN_EXPOSURE.clamp(e.minimum, e.maximum)));
    }
    Some((saved, range))
}

/// Sets the focus and says whether the camera took it.
fn set_focus(dev: &Device, focus: i64) -> bool {
    set(dev, FOCUS_ABSOLUTE, Value::Integer(focus)) && get(dev, FOCUS_ABSOLUTE) == Some(Value::Integer(focus))
}

/// The values first, while focus and exposure are still manual, then the
/// automatic modes.
fn restore(dev: &Device, saved: Saved) {
    let (values, modes): (Vec<_>, Vec<_>) =
        saved.0.into_iter().partition(|c| c.id == FOCUS_ABSOLUTE || c.id == EXPOSURE_ABSOLUTE);
    for c in values.into_iter().chain(modes.into_iter().rev()) {
        let _ = dev.set_control(c);
    }
}

pub struct Camera {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl Camera {
    /// Opens `device` and reads QR codes until stopped. `on_text` gets each
    /// QR not read in the last moments; returning true stops.
    /// `on_preview` gets a picture of what the camera sees, ~10 times a second.
    /// `screen`: the codes are on Goldfish's screen, held close (see the top).
    pub fn start(
        device: &str,
        screen: bool,
        mut on_text: impl FnMut(String) -> bool + Send + 'static,
        mut on_preview: impl FnMut(Preview) + Send + 'static,
    ) -> Res<Camera> {
        let stop = Arc::new(AtomicBool::new(false));
        let (ready_tx, ready_rx) = mpsc::channel::<Res<()>>();
        let device = device.to_string();
        let stop_flag = stop.clone();
        let thread = std::thread::spawn(move || {
            let (dev, fmt) = match open(&device) {
                Ok(v) => v,
                Err(e) => return drop(ready_tx.send(Err(camera_error(&device, &e)))),
            };
            if fmt.fourcc != YUYV && fmt.fourcc != MJPG {
                return drop(ready_tx.send(Err(format!(
                    "This camera doesn't give a picture format the companion reads (MJPEG or YUYV, it offers {}). Try another one with GOLDFISH_CAMERA.",
                    fmt.fourcc
                ))));
            }
            let mut stream = match MmapStream::with_buffers(&dev, Type::VideoCapture, 4) {
                Ok(s) => s,
                Err(e) => return drop(ready_tx.send(Err(camera_error(&device, &e)))),
            };
            let _ = ready_tx.send(Ok(()));
            let (w, h, stride) = (fmt.width as usize, fmt.height as usize, fmt.stride as usize);
            let mut grey = vec![0u8; w * h];
            let mut seen = HashSet::new();
            let mut last_new = std::time::Instant::now();
            let mut jpeg = Vec::new();
            let mut last_preview = std::time::Instant::now() - PREVIEW_EVERY;
            let started = std::time::Instant::now();
            // Set for the screen once the first frame is in, the focus
            // checked and set again until the camera has it.
            let mut tuned: Option<(Saved, FocusSearch)> = None;
            let mut tried = !screen;   // the screen settings, once: a camera without a manual focus stays as it is
            let mut want_focus = None;
            let mut focus_tries = 0;
            while !stop_flag.load(Ordering::Relaxed) {
                let Ok((buf, meta)) = stream.next() else { break };
                if !tried {
                    tried = true;
                    if let Some((saved, range)) = screen_settings(&dev) {
                        let known = *KNOWN_FOCUS.lock().unwrap();
                        let search = FocusSearch::new(range, started.elapsed(), known);
                        want_focus = Some(search.focus());
                        tuned = Some((saved, search));
                    }
                }
                // A focus the camera doesn't take (autofocus it won't turn
                // off, a value it rounds) is given up after a few frames.
                if let Some(f) = want_focus {
                    focus_tries += 1;
                    if set_focus(&dev, f) || focus_tries >= FOCUS_TRIES {
                        want_focus = None;
                    }
                }
                let ok = if fmt.fourcc == MJPG {
                    let used = (meta.bytesused as usize).min(buf.len());
                    jpeg_grey(&buf[..used], w, h, &mut jpeg, &mut grey)
                } else {
                    yuyv_grey(buf, stride, w, h, &mut grey)
                };
                if !ok {
                    continue;
                }
                let show = last_preview.elapsed() >= PREVIEW_EVERY;
                let (found, codes) = read_frame(&grey, w, h, &seen, show);
                if let Some((_, search)) = &mut tuned {
                    let read = found.is_some() || codes.iter().any(|c| c.read);
                    if let Some(f) = search.frame(started.elapsed(), read) {
                        want_focus = Some(f);
                        focus_tries = 0;
                    }
                }
                if show {
                    last_preview = std::time::Instant::now();
                    on_preview(preview(&grey, w, h, codes));
                }
                if found.is_none() && last_new.elapsed() >= FORGET_AFTER {
                    seen.clear();
                }
                if let Some(text) = found {
                    seen.insert(text.clone());
                    last_new = std::time::Instant::now();
                    if on_text(text) {
                        break;
                    }
                }
            }
            if let Some((saved, search)) = tuned {
                if let Some(f) = search.found() {
                    *KNOWN_FOCUS.lock().unwrap() = Some(f);
                }
                restore(&dev, saved);
            }
        });
        ready_rx.recv().map_err(|e| e.to_string())??;
        Ok(Camera { stop, thread: Some(thread) })
    }
}

impl Drop for Camera {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if let Some(t) = self.thread.take() {
            if t.thread().id() != std::thread::current().id() {
                let _ = t.join();
            }
        }
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    const KEY: &str = "[09213e05/84h/0h/0h]zpub6s1MsyKgG2Ku4QyxAvaBtoU78K4NJM4XGnyxbib36aGw5UV3DDrqJzni1ags3S1VUTdYB4PQqzhov6bfEfEzMSJGGfHXUN2b8goNECMRZ5v";

    /// A 640x480 grey camera frame of QR codes on a white card (each at its
    /// left edge `x`, top 120), `px` camera pixels a module, turned by
    /// `degrees`, each pixel the average of 4x4 samples (a little blur), in
    /// the dull contrast of a webcam looking at a screen.
    pub(crate) fn shot(codes: &[(&str, f32)], px: f32, degrees: f32) -> Vec<u8> {
        let (w, h) = (640usize, 480usize);
        let grids: Vec<_> = codes
            .iter()
            .map(|(text, x)| {
                let c = qrcode::QrCode::with_error_correction_level(text, qrcode::EcLevel::L).unwrap();
                (c.width(), c.to_colors(), *x)
            })
            .collect();
        let (sin, cos) = degrees.to_radians().sin_cos();
        let dark_at = |fx: f32, fy: f32| {
            // turned about the frame's centre
            let (dx, dy) = (fx - w as f32 / 2.0, fy - h as f32 / 2.0);
            let (fx, fy) = (w as f32 / 2.0 + dx * cos - dy * sin, h as f32 / 2.0 + dx * sin + dy * cos);
            for (n, colors, x0) in &grids {
                let (mx, my) = ((fx - x0) / px, (fy - 120.0) / px);
                if mx >= 0.0 && my >= 0.0 && (mx as usize) < *n && (my as usize) < *n {
                    return colors[my as usize * n + mx as usize] == qrcode::Color::Dark;
                }
            }
            false
        };
        let mut out = vec![0u8; w * h];
        for y in 0..h {
            for x in 0..w {
                let dark = (0..16).filter(|i| dark_at(x as f32 + (i % 4) as f32 / 4.0, y as f32 + (i / 4) as f32 / 4.0)).count();
                out[y * w + x] = (190 - dark * 130 / 16) as u8;
            }
        }
        out
    }

    #[test]
    fn reads_a_key_far_from_the_camera() {
        // Goldfish's Connect wallet key is 41 modules: at 1.75 pixels a
        // module it's 72 pixels wide, about 16 cm from a 640x480 webcam
        let frame = shot(&[(KEY, 280.0)], 1.75, 4.0);
        let (text, codes) = read_frame(&frame, 640, 480, &HashSet::new(), true);
        assert_eq!(text.as_deref(), Some(KEY));
        assert!(codes.iter().any(|c| c.read));
    }

    #[test]
    fn reads_every_code_in_view_in_turn() {
        // the backup sheet's descriptor in parts, three in view at once and
        // the picture not changing: each is read once, none is left out
        let parts = ["UR:BYTES/1-3/FIRST", "UR:BYTES/2-3/SECOND", "UR:BYTES/3-3/THIRD"];
        let frame = shot(&[(parts[0], 40.0), (parts[1], 260.0), (parts[2], 480.0)], 4.0, 0.0);
        let mut seen = HashSet::new();
        while let (Some(text), _) = read_frame(&frame, 640, 480, &seen, false) {
            assert!(seen.insert(text), "read twice");
        }
        assert_eq!(seen, parts.iter().map(|p| p.to_string()).collect());
    }

    const C920: FocusRange = FocusRange { min: 0, max: 250, step: 5 };
    const MS: fn(u64) -> Duration = Duration::from_millis;

    #[test]
    fn focus_search_starts_near_and_steps_outward_over_the_range() {
        let s = FocusSearch::new(C920, MS(0), None);
        // 85 is where a C920 read the board 6 cm away; steps of 15
        assert_eq!(s.focus(), 85);
        assert_eq!(&s.order[..5], &[85, 100, 70, 115, 55]);
        assert!(s.order.iter().all(|f| (0..=250).contains(f) && f % 5 == 0));
        // every 15 from 10 to 250 once: no stretch of 20 (one distance's sharp range) is missed
        let mut sorted = s.order.clone();
        sorted.sort();
        assert!(sorted.windows(2).all(|w| w[1] - w[0] == 15), "{sorted:?}");
        assert_eq!((sorted[0], *sorted.last().unwrap()), (10, 250));
        // a camera with an odd range and a coarse step still gets every step in range
        let odd = FocusSearch::new(FocusRange { min: 1, max: 9, step: 4 }, MS(0), None);
        assert_eq!(odd.order, vec![5, 9, 1]);
    }

    /// Runs a search at 30 frames a second for `secs` against a lens whose
    /// share of frames that read is `share(focus)`; the focus it ends at.
    fn settle(share: impl Fn(i64) -> f32, secs: u64, s: &mut FocusSearch, t0: u64) -> i64 {
        let mut f = s.focus();
        let mut acc = 0.0;
        for i in 0..secs * 30 {
            acc += share(f);
            let read = acc >= 1.0;
            if read {
                acc -= 1.0;
            }
            if let Some(n) = s.frame(MS(t0 + i * 1000 / 30), read) {
                f = n;
            }
        }
        f
    }

    #[test]
    fn focus_search_moves_on_without_reads() {
        let mut s = FocusSearch::new(C920, MS(0), None);
        // nothing judged while the lens settles, then a dwell with no read moves on
        assert_eq!(s.frame(MS(100), false), None);
        assert_eq!(s.frame(MS(700), false), None);
        assert_eq!(s.frame(MS(750), false), Some(100));
        assert_eq!(s.frame(MS(1500), false), Some(70));
    }

    #[test]
    fn focus_search_climbs_to_where_most_frames_read() {
        // as seen on a C920: 1 frame in 10 reads at 100, half at 115; best at 130
        let lens = |f: i64| (0.9 - (f - 130).abs() as f32 * 0.035).max(0.0);
        let mut s = FocusSearch::new(C920, MS(0), None);
        // within half a climbing step (10) of the best
        let f = settle(lens, 15, &mut s, 0);
        assert!((f - 130).abs() <= 5, "{f}");
        // and stays there
        assert_eq!(settle(lens, 10, &mut s, 15_000), f);
        // the other way round: best below where it first read
        let lens = |f: i64| (0.9 - (f - 60).abs() as f32 * 0.035).max(0.0);
        let mut s = FocusSearch::new(C920, MS(0), None);
        let f = settle(lens, 15, &mut s, 0);
        assert!((f - 60).abs() <= 5, "{f}");
    }

    #[test]
    fn focus_search_starts_where_the_last_scan_read() {
        let lens = |f: i64| (0.9 - (f - 120).abs() as f32 * 0.035).max(0.0);
        let mut s = FocusSearch::new(C920, MS(0), None);
        let f = settle(lens, 15, &mut s, 0);
        assert_eq!(s.found(), Some(f));
        // the next scan holds there from the start, no climbing
        let mut next = FocusSearch::new(C920, MS(0), Some(f));
        assert_eq!(next.focus(), f);
        for i in 0..300u64 {
            assert_eq!(next.frame(MS(i * 33), i % 2 == 0), None, "{i}");
        }
        // and searches if nothing reads there (the board held elsewhere)
        let mut next = FocusSearch::new(C920, MS(0), Some(f));
        assert!((0..60u64).any(|i| next.frame(MS(i * 33), false).is_some()));
    }

    #[test]
    fn focus_search_climbs_again_when_fewer_frames_read() {
        let mut s = FocusSearch::new(C920, MS(0), None);
        let f = settle(|f: i64| (0.9 - (f - 120).abs() as f32 * 0.035).max(0.0), 15, &mut s, 0);
        assert!((f - 120).abs() <= 5, "{f}");
        // the board moved closer: still a few reads here, but most at 150
        let moved = |f: i64| (0.9 - (f - 150).abs() as f32 * 0.03).max(0.0);
        let g = settle(moved, 20, &mut s, 15_000);
        assert!((g - 150).abs() <= 5, "{g}");
    }

    #[test]
    fn focus_search_starts_again_when_the_board_goes() {
        let lens = |f: i64| if (80..=90).contains(&f) { 0.8 } else { 0.0 };
        let mut s = FocusSearch::new(C920, MS(0), None);
        assert_eq!(settle(lens, 10, &mut s, 0), 85);
        // moved closer: the search finds it again
        let lens = |f: i64| if (110..=120).contains(&f) { 0.8 } else { 0.0 };
        assert_eq!(settle(lens, 20, &mut s, 10_000), 115);
    }

    #[test]
    fn reads_a_dense_256_byte_frame() {
        // Goldfish's densest signed frame: a 256-byte fragment as a UR part,
        // 69 modules, here at 2.5 camera pixels a module
        let part = format!("UR:CRYPTO-PSBT/7-23/{}", "LPAMCHCFATTTCYADSWBY".repeat(28));
        let part = &part[..part.len().min(541)];
        let frame = shot(&[(part, 200.0)], 2.5, 2.0);
        assert_eq!(read_frame(&frame, 640, 480, &HashSet::new(), false).0.as_deref(), Some(part));
    }

    #[test]
    fn same_code_again_is_not_news() {
        let frame = shot(&[(KEY, 200.0)], 3.0, 0.0);
        let seen = HashSet::from([KEY.to_string()]);
        assert_eq!(read_frame(&frame, 640, 480, &seen, false).0, None);
    }

    /// A 32x16 MJPEG frame as a webcam sends it: 4:2:2, no JFIF or AVI1
    /// marker and no Huffman tables (the standard ones were used and left
    /// out). A checkerboard of 8-pixel squares, light at the top left.
    const BARE_MJPEG: &[u8] = &[
        0xff, 0xd8, 0xff, 0xdb, 0x00, 0x43, 0x00, 0x03, 0x02, 0x02, 0x03, 0x02, 0x02, 0x03, 0x03, 0x03,
        0x03, 0x04, 0x03, 0x03, 0x04, 0x05, 0x08, 0x05, 0x05, 0x04, 0x04, 0x05, 0x0a, 0x07, 0x07, 0x06,
        0x08, 0x0c, 0x0a, 0x0c, 0x0c, 0x0b, 0x0a, 0x0b, 0x0b, 0x0d, 0x0e, 0x12, 0x10, 0x0d, 0x0e, 0x11,
        0x0e, 0x0b, 0x0b, 0x10, 0x16, 0x10, 0x11, 0x13, 0x14, 0x15, 0x15, 0x15, 0x0c, 0x0f, 0x17, 0x18,
        0x16, 0x14, 0x18, 0x12, 0x14, 0x15, 0x14, 0xff, 0xdb, 0x00, 0x43, 0x01, 0x03, 0x04, 0x04, 0x05,
        0x04, 0x05, 0x09, 0x05, 0x05, 0x09, 0x14, 0x0d, 0x0b, 0x0d, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14,
        0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14,
        0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14,
        0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0x14, 0xff, 0xc0, 0x00, 0x11,
        0x08, 0x00, 0x10, 0x00, 0x20, 0x03, 0x01, 0x21, 0x00, 0x02, 0x11, 0x01, 0x03, 0x11, 0x01, 0xff,
        0xda, 0x00, 0x0c, 0x03, 0x01, 0x00, 0x02, 0x11, 0x03, 0x11, 0x00, 0x3f, 0x00, 0xfb, 0xd6, 0xbf,
        0x07, 0xe8, 0x03, 0xf7, 0x82, 0xbf, 0x07, 0xe8, 0x00, 0xaf, 0xde, 0x0a, 0x00, 0xfc, 0x1f, 0xaf,
        0xde, 0x0a, 0x00, 0xff, 0xd9,
    ];

    #[test]
    fn reads_mjpeg_without_huffman_tables_or_avi1() {
        let mut grey = vec![0u8; 32 * 16];
        assert!(jpeg_grey(BARE_MJPEG, 32, 16, &mut Vec::new(), &mut grey));
        assert!(grey[3 * 32 + 3] > 180 && grey[3 * 32 + 11] < 80 && grey[11 * 32 + 3] < 80, "{grey:?}");
        // and a frame of another size is turned away
        assert!(!jpeg_grey(BARE_MJPEG, 640, 480, &mut Vec::new(), &mut vec![0; 640 * 480]));
    }

    #[test]
    fn preview_keeps_the_middle_four_by_three() {
        // a 1280x720 frame: its middle 960x720 shown at 320x240
        let grey = vec![128u8; 1280 * 720];
        let code = Outline { corners: [(160, 0), (1120, 0), (1120, 720), (160, 720)], read: true };
        let p = preview(&grey, 1280, 720, vec![code]);
        assert_eq!((p.width, p.height), (320, 240));
        assert_eq!(p.codes[0].corners, [(0, 0), (320, 0), (320, 240), (0, 240)]);
    }
}
