//! Times Dove's camera reading an animated UR off Goldfish's screen:
//! `cargo run --example scan_time -- [screen|plain] [trials]`. Measurement
//! tool for firmware/docs/dense-qr-test.md, not part of the app.
use std::sync::mpsc;
use std::time::{Duration, Instant};

use companion::camera::Camera;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let screen = args.get(1).map_or(true, |a| a != "plain");
    let trials: usize = args.get(2).and_then(|a| a.parse().ok()).unwrap_or(3);
    let device = std::env::var("GOLDFISH_CAMERA").unwrap_or_else(|_| "/dev/video0".into());
    for t in 0..trials {
        let (tx, rx) = mpsc::channel();
        let start = Instant::now();
        let mut dec = ur::Decoder::default();
        let mut parts = 0;
        let mut first: Option<Duration> = None;
        let cam = Camera::start(&device, screen, move |text| {
            let lower = text.to_lowercase();
            if !lower.starts_with("ur:crypto-psbt/") || dec.receive(&lower).is_err() {
                return false;
            }
            parts += 1;
            first.get_or_insert(start.elapsed());
            if dec.complete() {
                let len = dec.message().ok().flatten().map_or(0, |m| m.len());
                let _ = tx.send((start.elapsed(), first.unwrap(), parts, len));
                return true;
            }
            false
        }, |_| {}).expect("camera");
        match rx.recv_timeout(Duration::from_secs(90)) {
            Ok((done, first, parts, len)) => println!(
                "trial {t}: {len} B in {:.1} s (first part at {:.1} s, {parts} parts read)",
                done.as_secs_f32(), first.as_secs_f32()),
            Err(_) => println!("trial {t}: not complete after 90 s"),
        }
        drop(cam);
        std::thread::sleep(Duration::from_secs(2));
    }
}
