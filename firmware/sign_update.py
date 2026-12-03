"""Signs a board build for the microSD card update (src/app/fw_update.h):
writes goldfish.bin = firmware.bin + a 64-byte BIP-340 Schnorr signature over
SHA-256(firmware.bin).

PROTOTYPE: the key is firmware/fw_signing_dev.key (hex secret, ignored by git),
whose x-only public key is FW_SIGNING_KEY in src/app/fw_update.cpp.

Run from firmware/, after pio run:
    uv run --with-requirements e2e/requirements.txt python sign_update.py [firmware.bin] [goldfish.bin]
"""
import hashlib
import sys

from embit.ec import PrivateKey

src = sys.argv[1] if len(sys.argv) > 1 else ".pio/build/rp2350_touch_lcd_2/firmware.bin"
out = sys.argv[2] if len(sys.argv) > 2 else "goldfish.bin"

key = PrivateKey(bytes.fromhex(open("fw_signing_dev.key").read().strip()))
fw = open(src, "rb").read()
sig = key.schnorr_sign(hashlib.sha256(fw).digest()).serialize()
assert len(sig) == 64
open(out, "wb").write(fw + sig)
print(f"{out}: {len(fw)} bytes of firmware + signature, key {key.xonly().hex()}")
