//! Webcam QR reader. Capture happens in Rust, not in the webview:
//! WebKitGTK's getUserMedia is unreliable. On Linux through V4L2, whose YUYV
//! frames carry the grey image the QR decoder wants in every other byte; on
//! macOS and Windows through nokhwa (AVFoundation, Media Foundation), asking
//! for a format with a grey plane too, so no conversion anywhere.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread::JoinHandle;
use std::time::Instant;

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde::Serialize;

use crate::Res;

/// What the page shows of the camera: a half-size grey frame (base64, one
/// byte a pixel) and the outline of each QR code found in it, `read` once
/// its content was decoded.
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

/// The camera to open unless GOLDFISH_CAMERA names another: a device path
/// on Linux, a camera's number on macOS and Windows.
#[cfg(target_os = "linux")]
pub const DEFAULT_DEVICE: &str = "/dev/video0";
#[cfg(not(target_os = "linux"))]
pub const DEFAULT_DEVICE: &str = "0";

/// Finds QR codes in one grey frame and makes the previews: the part every
/// platform shares.
struct Frames {
    last: String,
    last_preview: Instant,
}

impl Frames {
    fn new() -> Self {
        Frames { last: String::new(), last_preview: Instant::now() - PREVIEW_EVERY }
    }

    /// A `w`×`h` frame whose grey value at (x, y) is `px(x, y)`. Returns
    /// the text of a QR that differs from the last one read, if any.
    fn read(&mut self, w: usize, h: usize, px: impl Fn(usize, usize) -> u8, on_preview: &mut impl FnMut(Preview)) -> Option<String> {
        let mut img = rqrr::PreparedImage::prepare_from_greyscale(w, h, |x, y| px(x, y));
        let mut codes = vec![];
        let mut found = None;
        for grid in img.detect_grids() {
            let decoded = grid.decode().ok().map(|(_, text)| text);
            codes.push(Outline {
                corners: grid.bounds.map(|p| (p.x / 2, p.y / 2)),
                read: decoded.is_some(),
            });
            if let Some(text) = decoded {
                if text != self.last && found.is_none() {
                    found = Some(text);
                }
            }
        }
        if self.last_preview.elapsed() >= PREVIEW_EVERY {
            self.last_preview = Instant::now();
            let (pw, ph) = (w / 2, h / 2);
            let mut grey = Vec::with_capacity(pw * ph);
            for y in 0..ph {
                grey.extend((0..pw).map(|x| px(2 * x, 2 * y)));
            }
            on_preview(Preview { width: pw, height: ph, grey: B64.encode(grey), codes });
        }
        if let Some(text) = &found {
            self.last = text.clone();
        }
        found
    }
}

/// How a frame from nokhwa (macOS, Windows) holds its grey picture.
#[cfg_attr(target_os = "linux", allow(dead_code))]
#[derive(Clone, Copy, Debug, PartialEq)]
enum GreyLayout {
    /// grey, colour, grey, colour, …
    Yuyv,
    /// a grey plane, then half as many rows of colour
    Nv12,
    /// grey only
    Grey,
}

/// Where a `w`×`h` frame of `len` bytes keeps its grey pixels: the row
/// length and the step from one pixel to the next, or None if the frame is
/// too short to hold the picture. Rows can be padded past the width, so the
/// row length comes from `len`: h rows of YUYV or grey, 1.5 h of NV12.
#[cfg_attr(target_os = "linux", allow(dead_code))]
fn grey_stride(layout: GreyLayout, len: usize, w: usize, h: usize) -> Option<(usize, usize)> {
    if w == 0 || h == 0 {
        return None;
    }
    let (stride, step) = match layout {
        GreyLayout::Yuyv => (len / h, 2),
        GreyLayout::Grey => (len / h, 1),
        GreyLayout::Nv12 => (len * 2 / (3 * h), 1),
    };
    (stride >= step * w).then_some((stride, step))
}

/// What a person can do about a camera that won't open.
#[cfg(target_os = "linux")]
fn camera_error(device: &str, e: &std::io::Error) -> String {
    match e.raw_os_error() {
        Some(16) => "The camera is in use by another app. Close that app and try again.".into(),
        Some(2) | Some(19) => format!("No camera at {device}. Plug one in, or set GOLDFISH_CAMERA to another device."),
        Some(13) => format!("No permission to use {device}. Add your user to the video group and log in again."),
        _ => format!("The camera at {device} didn't open ({e})."),
    }
}

pub struct Camera {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl Camera {
    /// Opens `device` and reads QR codes until stopped. `on_text` gets each
    /// QR whose content differs from the last one; returning true stops.
    /// `on_preview` gets a picture of what the camera sees, ~10 times a second.
    pub fn start(
        device: &str,
        on_text: impl FnMut(String) -> bool + Send + 'static,
        on_preview: impl FnMut(Preview) + Send + 'static,
    ) -> Res<Camera> {
        let stop = Arc::new(AtomicBool::new(false));
        let (ready_tx, ready_rx) = mpsc::channel::<Res<()>>();
        let device = device.to_string();
        let stop_flag = stop.clone();
        let thread = std::thread::spawn(move || capture(&device, &stop_flag, &ready_tx, on_text, on_preview));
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

/// Reads frames until `stop` or `on_text` says so. Tells `ready` whether the
/// camera opened.
#[cfg(target_os = "linux")]
fn capture(
    device: &str,
    stop: &AtomicBool,
    ready: &mpsc::Sender<Res<()>>,
    mut on_text: impl FnMut(String) -> bool,
    mut on_preview: impl FnMut(Preview),
) {
    use v4l::buffer::Type;
    use v4l::io::traits::CaptureStream;
    use v4l::prelude::*;
    use v4l::video::Capture;
    use v4l::FourCC;

    let opened = (|| -> std::io::Result<_> {
        let dev = Device::with_path(device)?;
        let mut fmt = dev.format()?;
        fmt.width = 640;
        fmt.height = 480;
        fmt.fourcc = FourCC::new(b"YUYV");
        let fmt = dev.set_format(&fmt)?;
        Ok((dev, fmt))
    })();
    let (dev, fmt) = match opened {
        Ok(v) => v,
        Err(e) => return drop(ready.send(Err(camera_error(device, &e)))),
    };
    if fmt.fourcc != FourCC::new(b"YUYV") {
        return drop(ready.send(Err(format!(
            "This camera doesn't give the picture format the companion reads (YUYV, it offers {}). Try another one with GOLDFISH_CAMERA.",
            fmt.fourcc
        ))));
    }
    let mut stream = match MmapStream::with_buffers(&dev, Type::VideoCapture, 4) {
        Ok(s) => s,
        Err(e) => return drop(ready.send(Err(camera_error(device, &e)))),
    };
    let _ = ready.send(Ok(()));
    let (w, h, stride) = (fmt.width as usize, fmt.height as usize, fmt.stride as usize);
    let mut frames = Frames::new();
    while !stop.load(Ordering::Relaxed) {
        let Ok((buf, _)) = stream.next() else { break };
        if buf.len() < h * stride {
            continue;
        }
        if let Some(text) = frames.read(w, h, |x, y| buf[y * stride + 2 * x], &mut on_preview) {
            if on_text(text) {
                return;
            }
        }
    }
}

#[cfg(not(target_os = "linux"))]
fn capture(
    device: &str,
    stop: &AtomicBool,
    ready: &mpsc::Sender<Res<()>>,
    mut on_text: impl FnMut(String) -> bool,
    mut on_preview: impl FnMut(Preview),
) {
    use nokhwa::utils::{CameraFormat, CameraIndex, FrameFormat, RequestedFormat, RequestedFormatType};

    // Formats with a plain grey (luma) plane: no JPEG decoding.
    const GREY_FORMATS: &[FrameFormat] = &[FrameFormat::YUYV, FrameFormat::NV12, FrameFormat::GRAY];

    // Media Foundation needs COM on this thread; nokhwa sets it up only on
    // the first thread that opens a camera, and each scan has its own.
    #[cfg(target_os = "windows")]
    {
        #[link(name = "ole32")]
        extern "system" {
            fn CoInitializeEx(reserved: *mut std::ffi::c_void, coinit: u32) -> i32;
        }
        // Apartment-threaded, no OLE1 DDE: what nokhwa asks for, so its own
        // call on the first thread agrees instead of failing.
        const COINIT_APARTMENTTHREADED_NO_DDE: u32 = 0x2 | 0x4;
        unsafe { CoInitializeEx(std::ptr::null_mut(), COINIT_APARTMENTTHREADED_NO_DDE) };
    }

    // macOS asks the person once; the answer comes back on another thread.
    #[cfg(target_os = "macos")]
    if !nokhwa::nokhwa_check() {
        let (tx, rx) = mpsc::channel();
        nokhwa::nokhwa_initialize(move |granted| drop(tx.send(granted)));
        if !rx.recv().unwrap_or(false) {
            return drop(ready.send(Err(
                "Dove may not use the camera. Allow it in System Settings, Privacy & Security, Camera, and try again.".into(),
            )));
        }
    }

    let index = device.parse().map(CameraIndex::Index).unwrap_or_else(|_| CameraIndex::String(device.into()));
    let want = RequestedFormat::with_formats(
        RequestedFormatType::Closest(CameraFormat::new_from(640, 480, FrameFormat::YUYV, 30)),
        GREY_FORMATS,
    );
    let opened = nokhwa::Camera::new(index, want).and_then(|mut cam| cam.open_stream().map(|_| cam));
    let mut cam = match opened {
        Ok(c) => c,
        Err(e) => {
            return drop(ready.send(Err(format!(
                "The camera didn't open ({e}). Close any other app using it, or set GOLDFISH_CAMERA to another camera's number."
            ))))
        }
    };
    // Ready once the first frame shows the camera gives a picture Dove can
    // read; otherwise the scan screen would stay dark with no reason given.
    let mut ready = Some(ready);
    let mut frames = Frames::new();
    while !stop.load(Ordering::Relaxed) {
        let frame = match cam.frame() {
            Ok(f) => f,
            Err(e) => {
                if let Some(r) = ready.take() {
                    let _ = r.send(Err(format!("The camera opened but gave no picture ({e}).")));
                }
                break;
            }
        };
        let res = frame.resolution();
        let (w, h) = (res.width() as usize, res.height() as usize);
        let buf = frame.buffer();
        let layout = match frame.source_frame_format() {
            FrameFormat::YUYV => Some(GreyLayout::Yuyv),
            FrameFormat::NV12 => Some(GreyLayout::Nv12),
            FrameFormat::GRAY => Some(GreyLayout::Grey),
            _ => None,
        };
        let Some((stride, step)) = layout.and_then(|l| grey_stride(l, buf.len(), w, h)) else {
            if let Some(r) = ready.take() {
                let _ = r.send(Err(format!(
                    "This camera gives {} pictures, which Dove can't read. Try another one with GOLDFISH_CAMERA.",
                    frame.source_frame_format()
                )));
                break;
            }
            continue;
        };
        if let Some(r) = ready.take() {
            let _ = r.send(Ok(()));
        }
        if let Some(text) = frames.read(w, h, |x, y| buf[y * stride + step * x], &mut on_preview) {
            if on_text(text) {
                break;
            }
        }
    }
    let _ = cam.stop_stream();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn grey_rows_from_the_buffer() {
        // packed 640x480
        assert_eq!(grey_stride(GreyLayout::Yuyv, 640 * 480 * 2, 640, 480), Some((1280, 2)));
        assert_eq!(grey_stride(GreyLayout::Nv12, 640 * 480 * 3 / 2, 640, 480), Some((640, 1)));
        assert_eq!(grey_stride(GreyLayout::Grey, 640 * 480, 640, 480), Some((640, 1)));
        // rows padded to 704 bytes of grey
        assert_eq!(grey_stride(GreyLayout::Nv12, 704 * 480 * 3 / 2, 640, 480), Some((704, 1)));
        assert_eq!(grey_stride(GreyLayout::Yuyv, 1408 * 480, 640, 480), Some((1408, 2)));
        // too short, or no picture
        assert_eq!(grey_stride(GreyLayout::Yuyv, 640 * 480, 640, 480), None);
        assert_eq!(grey_stride(GreyLayout::Nv12, 640 * 480, 640, 480), None);
        assert_eq!(grey_stride(GreyLayout::Grey, 0, 0, 0), None);
    }
}
