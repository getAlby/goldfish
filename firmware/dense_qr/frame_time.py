import serial, time, statistics as st, json
s = serial.Serial('/dev/ttyACM0', 115200, timeout=0.2)
def cmd(c): s.write((c + '\n').encode()); s.flush()
def frames(n, skip=2):
    out, buf, t = [], b'', time.time()
    while len(out) < n + skip and time.time() - t < 30:
        buf += s.read(4096)
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            f = line.decode(errors='replace').split()
            if len(f) == 9 and f[:2] == ['GFD', 'f']:
                out.append([int(x) for x in f[5:9]])
    return out[skip:]
time.sleep(1.5); s.reset_input_buffer()
res = []
for length, frag in [(3000, 30), (5800, 91), (5800, 150), (5800, 256)]:
    for mask in [-1, 0, 3]:
        cmd(f'm {mask}')
        cmd(f'c {length} {frag} 150 200 204 0 100')
        time.sleep(0.3); s.reset_input_buffer()
        fr = frames(14)
        med = [st.median(c) / 1000 for c in zip(*fr)]
        res.append(dict(frag=frag, mask=mask, ur=med[0], qr=med[1], px=med[2], refr=med[3], tot=sum(med)))
        print(f'frag {frag:3} mask {mask:2}: ur {med[0]:5.1f} qr {med[1]:6.1f} px {med[2]:5.1f} refr {med[3]:5.1f}  total {sum(med):6.1f} ms', flush=True)
cmd('m -1')
json.dump(res, open('dense_qr/results/frame_time.json', 'w'))
