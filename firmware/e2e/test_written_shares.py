"""Shamir shares written by hand: Scan reads them like a written seed. Home's
Scan tells a share's page from a seed's by which word list reads it; Share
added scans the next one. The pages are SLIP-39's own test vector 4 (2 of 3,
handwriting/make_share_page.py). Never real funds.
"""
import shamir_mnemonic
from embit import bip32

from device import FIRMWARE
from flows import fingerprint_on_screen, type_words

SAMPLES = FIRMWARE / "sim" / "samples"
SHARE_A = "shadow pistol academic always adequate wildlife fancy gross oasis cylinder mustang wrist rescue view short owner flip making coding armed"
SHARE_B = "shadow pistol academic acid actress prayer class unknown daughter sweater depict flip twice unkind craft early superior advocate guest smoking"


def read_page(dev, path):
    dev.show_page(path)
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    dev.wait(200)   # past the fade-in
    dev.tap("Read")
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", ms=30000, what="the words to be read")


def listed_words(dev):
    texts = dev.texts()
    return [texts[i + 1] for i, t in enumerate(texts) if t.isdigit()]


def fix_unread(dev, share):
    """Check words as a user does with the paper beside it: each unread word
    opened, its best guess taken if it's right, otherwise typed (SLIP-39's
    keyboard)."""
    words = share.split()
    fixed = 0
    while "Matches my backup" not in dev.texts():
        fix = next(t for t in dev.texts() if t.startswith("Fix word "))
        want = words[int(fix.split()[-1]) - 1]
        dev.wait(200)
        dev.tap(fix)
        dev.wait_for(lambda: dev.screen == "PAGE_WORD", what="the word to open")
        dev.wait(500)
        if want in dev.texts():
            dev.tap(want)   # the best guess
        else:
            dev.tap("Type it")
            type_words(dev, want)
        dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", what="the list to come back")
        fixed += 1
        assert fixed <= 4, dev.text()
    assert listed_words(dev) == words or [w for w in dev.texts() if w in words] == words
    return fixed


def test_written_shares_load_the_wallet(dev):
    dev.tap("Scan")
    read_page(dev, SAMPLES / "handwritten_share_a.png")
    assert dev.texts()[0] == "Check words"
    print("share A:", dev.texts()[2], "-", fix_unread(dev, SHARE_A), "fixed")
    assert "valid" in dev.text().lower(), dev.text()
    dev.wait(200)
    dev.tap("Matches my backup")
    assert dev.screen == "SHARE_ADDED" and "1 of 2 shares in" in dev.text(), dev.text()
    dev.tap("Scan next share")
    assert dev.screen == "SCAN_SEED" and "Scan share" in dev.text()
    read_page(dev, SAMPLES / "handwritten_share_b.png")
    print("share B:", dev.texts()[2], "-", fix_unread(dev, SHARE_B), "fixed")
    dev.wait(200)
    dev.tap("Matches my backup")
    dev.wait_for(lambda: dev.screen == "WALLET", what="the wallet to load")
    want = bip32.HDKey.from_seed(shamir_mnemonic.combine_mnemonics([SHARE_A, SHARE_B])).my_fingerprint.hex()
    assert fingerprint_on_screen(dev) == want


def test_scan_share_refuses_a_seed_and_goes_back(dev):
    """Scan share takes shares only: a SeedQR doesn't join them, and Back
    returns to the shares so far."""
    from hostwallet import seedqr
    dev.tap("Enter words")
    dev.tap("Shamir share")
    type_words(dev, SHARE_A)
    dev.tap("Scan next share")
    assert "Scan share" in dev.text()
    dev.scan(seedqr("abandon " * 11 + "about", compact=True))
    assert dev.screen == "SCAN_SEED" and "That's a seed" in dev.text(), dev.text()
    dev.back()
    assert dev.screen == "SHARE_ADDED" and "1 of 2 shares in" in dev.text()


def test_seed_page_still_reads_as_a_seed(dev):
    """Home's Scan reads both lists; a seed's page stays a seed (12 words)."""
    dev.tap("Scan")
    read_page(dev, SAMPLES / "handwritten_page_demo.png")
    assert "All 12 read" in dev.text(), dev.text()
    assert "Scan share" not in dev.text()
