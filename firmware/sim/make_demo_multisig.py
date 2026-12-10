"""Writes sim/samples/multisig_happy_gold_fish_descriptor.png: a mainnet 2-of-2
wsh(sortedmulti) descriptor of the project's demo seed "happy gold fish swim
round glass tank sign forget hello again satoshi" (fingerprint 963ee9d9) and
the public BIP-39 test seed "abandon ... about", as plain text, for Load
multisig in the browser demo. Two keys, not three, so the code stays sparse
enough for the camera's 240x180 view.

Run from firmware/:
    uv run --with-requirements e2e/requirements.txt python sim/make_demo_multisig.py
"""
import qrcode
from embit import bip32, bip39
from embit.descriptor.checksum import add_checksum
from embit.networks import NETWORKS

OUT = "sim/samples/multisig_happy_gold_fish_descriptor.png"
PATH = "m/48h/0h/0h/2h"


def key(mnemonic):
    root = bip32.HDKey.from_seed(bip39.mnemonic_to_seed(mnemonic))
    xpub = root.derive(PATH).to_public().to_string(NETWORKS["main"]["xpub"])
    return f"[{root.my_fingerprint.hex()}{PATH[1:]}]{xpub}/<0;1>/*"


keys = [key("happy gold fish swim round glass tank sign forget hello again satoshi"),
        key("abandon " * 11 + "about")]
text = add_checksum("wsh(sortedmulti(2," + ",".join(keys) + "))")
qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=3, border=4)
qr.add_data(text)
qr.make(fit=True)
qr.make_image().convert("1").save(OUT)
print(OUT, len(text), "chars, version", qr.version)
print(text)
