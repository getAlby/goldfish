#!/bin/bash
# Board ~6 cm from a Logitech C920, facing it, full-screen 204 px QR, ECC L.
# Camera: focus 85 (sharp at this distance, from a sweep), manual exposure 20.
B="nice -n 19 uv run -q --with opencv-python-headless --with zxing-cpp==3.1.1 --with pyserial python dense_qr_read.py run --focus 85 --exposure 20 --timeout 120"
HD="--width 1920 --height 1080 --sharpen"
# A: fragment sizes at today's timing, 1080p with the sharpening fallback
for cfg in "5800 91" "5800 150" "5800 200" "5800 256" "3000 30" "3000 46" "16384 130" "16384 150" "16384 200" "16384 256"; do
  set -- $cfg; $B $HD --trials 2 --len $1 --frag $2 --snap results/snap_$2.png --label A-size
done
# B: faster frame timing
for ms in "150 200" "100 130" "60 80"; do
  for cfg in "5800 150" "5800 256" "16384 256"; do
    set -- $cfg; $B $HD --trials 2 --len $1 --frag $2 --ms ${ms% *} ${ms#* } --label B-timing
  done
done
# C: what Dove does today: 1280x720, no sharpening
for cfg in "5800 91" "5800 150" "5800 256"; do
  set -- $cfg; $B --width 1280 --height 720 --trials 2 --len $1 --frag $2 --label C-720p
done
