"""Update firmware: the case has no BOOT button, so the home screen offers
the microSD card (a signed goldfish.bin, src/app/fw_update.h) or a restart
into the USB bootloader. The simulator's card is the folder $SIM_SDCARD; it
quits where the board would restart."""
import hashlib
import os

import pytest
from embit.ec import PrivateKey

from device import FIRMWARE, Device

DEV_KEY = FIRMWARE / "fw_signing_dev.key"   # prototype signing key, only on the machine that made it


def version(dev):
    """The version label in the top right corner of Home."""
    return min((w for w in dev.widgets() if w.kind == "label" and w.text and w.x1 > 120), key=lambda w: w.y1)


@pytest.fixture
def card(tmp_path):
    """A plugged-in signer with an empty card; yields (device, card folder)."""
    folder = tmp_path / "sdcard"
    folder.mkdir()
    d = Device(tmp_path, env={"SIM_SDCARD": str(folder)})
    yield d, folder
    d.close()


def update_from_card(dev):
    dev._tap(version(dev))
    assert dev.screen == "UPDATE", dev.text()
    dev.tap("From card")


def signed(firmware, key):
    return firmware + key.schnorr_sign(hashlib.sha256(firmware).digest()).serialize()


def test_version_opens_update_and_cancel_returns(dev):
    assert dev.screen == "HOME"
    dev._tap(version(dev))
    assert dev.screen == "UPDATE", dev.text()
    assert "USB drive" in dev.text() and "microSD" in dev.text()
    dev.tap("Cancel")
    assert dev.screen == "HOME"


def test_restart_leaves_the_firmware(dev):
    dev._tap(version(dev))
    with pytest.raises(RuntimeError, match="died"):
        dev.tap("Restart as USB drive")
    assert dev.proc.wait(timeout=10) == 0


def test_no_card(tmp_path):
    d = Device(tmp_path, env={"SIM_SDCARD": str(tmp_path / "missing")})
    try:
        update_from_card(d)
        assert d.screen == "UPDATE" and "No card found" in d.text(), d.text()
    finally:
        d.close()


def test_no_file_on_the_card(card):
    dev, _ = card
    update_from_card(dev)
    assert "No goldfish.bin on the card" in dev.text(), dev.text()
    assert "From card" in dev.text()   # the buttons are back, to try again


def test_too_small(card):
    dev, folder = card
    (folder / "goldfish.bin").write_bytes(b"\0" * 64)
    update_from_card(dev)
    assert "isn't a Goldfish update" in dev.text(), dev.text()


def test_signed_by_someone_else(card):
    dev, folder = card
    (folder / "goldfish.bin").write_bytes(signed(os.urandom(5000), PrivateKey(os.urandom(32))))
    update_from_card(dev)
    assert "isn't signed by Goldfish" in dev.text(), dev.text()
    assert dev.proc.poll() is None   # still running: nothing installed


@pytest.mark.skipif(not DEV_KEY.exists(), reason="needs the prototype signing key")
def test_signed_update_restarts(card):
    dev, folder = card
    key = PrivateKey(bytes.fromhex(DEV_KEY.read_text().strip()))
    (folder / "goldfish.bin").write_bytes(signed(os.urandom(5000), key))
    with pytest.raises(RuntimeError, match="died"):
        update_from_card(dev)
    assert dev.proc.wait(timeout=10) == 0
