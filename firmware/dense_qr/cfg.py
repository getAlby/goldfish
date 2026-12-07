import serial,sys,time
s=serial.Serial('/dev/ttyACM0',115200,timeout=1); s.write(('c '+' '.join(sys.argv[1:])+'\n').encode()); time.sleep(0.6)
print([l for l in s.read(2000).decode().splitlines() if 'cfg' in l or 'err' in l])
