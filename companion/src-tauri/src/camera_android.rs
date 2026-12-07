//! Android's camera: the page opens it (getUserMedia) and sends grey frames
//! here through `frame`, for the same reader as the desktop's webcam
//! (`read_frame`). Same `Camera` API as the V4L2 one in camera.rs.

use std::collections::HashSet;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::Instant;

use base64::{engine::general_purpose::STANDARD as B64, Engine};

use super::{preview, read_frame, Preview, FORGET_AFTER};
use crate::Res;

struct Scan {
    on_text: Box<dyn FnMut(String) -> bool + Send>,
    on_preview: Box<dyn FnMut(Preview) + Send>,
    seen: HashSet<String>,
    last_new: Instant,
}

/// The scan in progress, fed by the page's frames.
static SCAN: Mutex<Option<Scan>> = Mutex::new(None);
/// Bumped on every start and stop, so a frame still being read can't put
/// back a scan that was stopped or replaced meanwhile.
static GEN: AtomicU64 = AtomicU64::new(0);

/// Its scan's generation: dropping it stops that scan only.
pub struct Camera(u64);

impl Camera {
    pub fn start(
        _device: &str,
        on_text: impl FnMut(String) -> bool + Send + 'static,
        on_preview: impl FnMut(Preview) + Send + 'static,
    ) -> Res<Camera> {
        let mut slot = SCAN.lock().unwrap();
        let gen = GEN.fetch_add(1, Ordering::SeqCst) + 1;
        *slot = Some(Scan {
            on_text: Box::new(on_text),
            on_preview: Box::new(on_preview),
            seen: HashSet::new(),
            last_new: Instant::now(),
        });
        Ok(Camera(gen))
    }
}

impl Drop for Camera {
    fn drop(&mut self) {
        let mut slot = SCAN.lock().unwrap();
        // a newer scan has replaced this one already: leave it running
        if GEN.load(Ordering::SeqCst) == self.0 {
            GEN.fetch_add(1, Ordering::SeqCst);
            slot.take();
        }
    }
}

/// One frame from the page: `grey` is base64, one byte a pixel.
pub fn frame(w: usize, h: usize, grey: &str) {
    let Ok(grey) = B64.decode(grey) else { return };
    if grey.len() < w * h {
        return;
    }
    // Taken out while reading: its callbacks lock the app's state.
    let (mut scan, gen) = {
        let mut slot = SCAN.lock().unwrap();
        let Some(scan) = slot.take() else { return };
        (scan, GEN.load(Ordering::SeqCst))
    };
    // the page sends about 8 frames a second: each one is a preview
    let (found, codes) = read_frame(&grey, w, h, &scan.seen, true);
    (scan.on_preview)(preview(&grey, w, h, codes));
    if found.is_none() && scan.last_new.elapsed() >= FORGET_AFTER {
        scan.seen.clear();
    }
    let done = match found {
        Some(text) => {
            scan.seen.insert(text.clone());
            scan.last_new = Instant::now();
            (scan.on_text)(text)
        }
        None => false,
    };
    let mut slot = SCAN.lock().unwrap();
    // unless it finished, or a stop or another scan came in meanwhile
    if !done && GEN.load(Ordering::SeqCst) == gen {
        *slot = Some(scan);
    }
}
