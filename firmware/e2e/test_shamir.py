"""Shamir backups (SLIP-39): New seed splits a seed into shares and never shows
the seed itself; Enter words takes shares back. Checked against Trezor's
reference implementation (shamir-mnemonic)."""
import hashlib

import shamir_mnemonic
from embit import bip32

from flows import fingerprint_on_screen, type_words

ROLLS = "22242454136553153234335553456544655622342664655563"   # fair-looking dice
# SLIP-39's own test vector 4: two shares of a 2-of-3 backup.
VECTOR_SHARES = [
    "shadow pistol academic always adequate wildlife fancy gross oasis cylinder mustang wrist rescue view short owner flip making coding armed",
    "shadow pistol academic acid actress prayer class unknown daughter sweater depict flip twice unkind craft early superior advocate guest smoking",
]


def roll(dev, rolls):
    for r in rolls:
        dev.tap_icon("DICE_" + r)


def fingerprint(master_secret):
    return bip32.HDKey.from_seed(master_secret).my_fingerprint.hex()


def share_on_screen(dev):
    texts = dev.texts()
    return " ".join(texts[i + 1] for i, t in enumerate(texts) if t.isdigit())


def next_after_scrolling(dev, label):
    """The button under a word list works once the list has been read to its end."""
    before = dev.texts()[0]
    dev.tap(label)
    assert dev.texts()[0] == before   # not before the end of the list
    for _ in range(6):
        dev.scroll_down()
        dev.wait(500)
    dev.tap(label)


def step(dev, row, plus):
    """A + or - on Shamir shares: row 0 Needed, row 1 Shares."""
    keys = [w for w in dev.widgets() if w.kind == "label" and w.text == ("+" if plus else "-")]
    dev._tap(sorted(keys, key=lambda w: w.y1)[row])


def make_shares(dev, needed=2, total=3):
    dev.tap("Create new seed")
    dev.tap("Shamir shares")
    assert dev.screen == "SHAMIR_SETUP"
    assert "Any 2 of the 3 shares" in dev.text()   # the usual start
    for _ in range(total - 3):
        step(dev, 1, True)
    for _ in range(3 - total):
        step(dev, 1, False)
    for _ in range(needed - 2):
        step(dev, 0, True)
    assert "Any %d of the %d shares" % (needed, total) in dev.text()
    dev.tap("Dice")
    roll(dev, ROLLS)
    assert "Keep them apart" in dev.text()
    dev.tap("I understand")
    shares = []
    for i in range(total):
        assert "Share %d of %d" % (i + 1, total) in dev.text()
        words = share_on_screen(dev)
        assert len(words.split()) == 20, words
        shares.append(words)
        next_after_scrolling(dev, "Next share" if i + 1 < total else "Written down")
    assert dev.screen == "SEED_READY" and "Shares ready" in dev.text()
    return shares, fingerprint_on_screen(dev)


def test_new_shares_combine_in_reference_code(dev):
    shares, fp = make_shares(dev)
    secret = shamir_mnemonic.combine_mnemonics(shares[:2])
    # The master secret comes from the rolls as for words (SHA256, 16 bytes) and
    # is the BIP-32 seed: its fingerprint is the one Shares ready shows.
    assert secret == hashlib.sha256(ROLLS.encode()).digest()[:16]
    assert fingerprint(secret) == fp
    for pair in ([shares[0], shares[2]], [shares[1], shares[2]]):
        assert shamir_mnemonic.combine_mnemonics(pair) == secret
    # The seed's own BIP-39 words are never on screen.
    dev.tap("Done")
    assert dev.screen == "HOME"


def test_three_of_five(dev):
    shares, fp = make_shares(dev, needed=3, total=5)
    secret = shamir_mnemonic.combine_mnemonics([shares[4], shares[0], shares[2]])
    assert fingerprint(secret) == fp
    try:
        shamir_mnemonic.combine_mnemonics(shares[:2])
        raise AssertionError("two of a 3-of-5 combined")
    except shamir_mnemonic.MnemonicError:
        pass


def enter_share(dev, words, first=False):
    if first:
        dev.tap("Enter words")
        dev.tap("Shamir share")
    type_words(dev, words)


def test_enter_shares_loads_wallet(dev):
    shares, fp = make_shares(dev)
    dev.tap("Done")
    enter_share(dev, shares[2], first=True)
    assert dev.screen == "SHARE_ADDED"
    assert "1 of 2 shares in" in dev.text()
    dev.tap("Type next share")
    type_words(dev, shares[0])
    assert dev.screen == "WALLET", dev.text()
    assert fingerprint_on_screen(dev) == fp
    dev.tap("Wallet options")
    assert "Back up as QR" not in dev.text()   # the shares are the backup


def test_reference_shares_load(dev):
    """Shares made elsewhere (SLIP-39's vector, as Trezor makes them)."""
    enter_share(dev, VECTOR_SHARES[1], first=True)
    dev.tap("Type next share")
    type_words(dev, VECTOR_SHARES[0])
    assert dev.screen == "WALLET", dev.text()
    assert fingerprint_on_screen(dev) == fingerprint(shamir_mnemonic.combine_mnemonics(VECTOR_SHARES))


def test_wrong_word_caught(dev):
    words = VECTOR_SHARES[0].split()
    words[5] = "zero"
    enter_share(dev, " ".join(words), first=True)
    assert dev.screen == "ENTER_WORDS"
    assert "checksum" in dev.text()
    assert "20 of 20" in dev.text()   # the words are kept, back to fix the wrong one


def test_same_share_twice_and_other_backup(dev):
    enter_share(dev, VECTOR_SHARES[0], first=True)
    dev.tap("Type next share")
    type_words(dev, VECTOR_SHARES[0])
    assert dev.screen == "SHARE_ADDED" and "in already" in dev.text()
    dev.tap("Type next share")
    other = shamir_mnemonic.generate_mnemonics(1, [(2, 3)], bytes(16))[0][0]
    type_words(dev, other)
    assert dev.screen == "SHARE_ADDED" and "another backup" in dev.text()
    dev.tap("Type next share")
    type_words(dev, VECTOR_SHARES[1])
    assert dev.screen == "WALLET"
