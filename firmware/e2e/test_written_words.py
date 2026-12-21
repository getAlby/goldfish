"""Scan seed: one screen for a SeedQR or a written backup. Written words are
read at a tap on the shutter or the picture, never by themselves; a QR never
starts it.

The page is a public test seed (handwriting/make_page.py). Never real funds.
"""
from PIL import Image

from device import FIRMWARE, Device
from flows import review_and_sign, type_words

PAGE = FIRMWARE / "sim" / "samples" / "handwritten_page.png"
GREY = Image.new("L", (240, 180), 128)


def test_written_page_waits_for_the_shutter(dev):
    dev.tap("Scan")
    assert dev.screen == "SCAN_SEED"
    dev.show_page(PAGE)
    dev.wait(6000)   # held still on the words: nothing is taken without a tap
    assert dev.screen == "SCAN_SEED", dev.text()
    assert "Hold still" not in dev.texts(), dev.text()
    w = dev._find("label", "{CAMERA}")   # the shutter
    dev.cmd("press %d %d" % ((w.x1 + w.x2) // 2, (w.y1 + w.y2) // 2))
    dev.cmd("release 50")
    assert "Hold still" in dev.texts(), dev.text()   # the camera is taking the picture now
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    assert "found" in dev.text()

    # Retake: the live camera again, and again nothing until a tap; one on the picture will do.
    dev.wait(200)   # past the fade-in: a tap during it is dropped
    dev.tap("Retake")
    assert dev.screen == "SCAN_SEED"
    dev.wait(5000)
    assert dev.screen == "SCAN_SEED", dev.text()
    dev.cmd("tap 120 138")   # the middle of the picture
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found again")


def test_status_gives_way_to_the_shutter_once_it_moves(dev):
    """A QR that isn't a seed says so; moving off it brings the shutter back."""
    dev.tap("Scan")
    dev.show(Image.open(FIRMWARE / "sim" / "samples" / "testpsbt_height_demise_base64.png").convert("L"))
    dev.wait(1500)
    assert "That's a transaction" in dev.texts(), dev.text()
    dev.show(GREY)
    dev.wait(100)
    assert "That's a transaction" not in dev.texts(), dev.text()
    assert "{CAMERA}" in dev.texts(), dev.text()   # the shutter


def test_failed_picture_says_so_until_it_moves(dev):
    """The camera gives no still: the status stays up until the view moves, then the shutter is back."""
    dev.tap("Scan")
    dev.show(Image.open(PAGE).convert("L"))   # words in the preview, but no still to take
    dev.wait(300)
    dev.shutter()
    assert "No picture yet" in dev.texts(), dev.text()
    dev.wait(1000)
    assert "No picture yet" in dev.texts(), dev.text()
    dev.show(GREY)
    dev.wait(100)
    assert "No picture yet" not in dev.texts(), dev.text()
    assert "{CAMERA}" in dev.texts(), dev.text()


def test_written_page_is_read(dev):
    """Read takes the words to the list, in the board's memory (the simulator
    has the board's heap: a step that doesn't fit shows "Out of memory")."""
    dev.tap("Scan")
    dev.show_page(PAGE)
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    dev.wait(200)   # past the fade-in
    dev.tap("Read")
    assert dev.screen == "PAGE_READING", dev.text()
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", ms=20000, what="the words to be read")


def test_qr_held_still_does_not_read_words(dev):
    """A QR that isn't a seed stays a QR: its modules are never taken for words."""
    dev.tap("Scan")
    dev.show(Image.open(FIRMWARE / "sim" / "samples" / "testpsbt_height_demise_base64.png").convert("L"))
    dev.wait(5000)
    assert dev.screen == "SCAN_SEED", dev.text()
    assert "That's a transaction" in dev.text()


DEMO_PSBT = FIRMWARE / "sim" / "samples" / "mainpsbt_happy_gold_fish_base64.png"


def sign_demo_transaction(dev):
    dev.look_away()
    dev.wait(200)   # past the fade-in
    dev.tap("Scan QR")
    dev.show(Image.open(DEMO_PSBT).convert("L"))
    dev.wait_for(lambda: dev.screen != "SCAN", ms=5000, what="the transaction to be read")
    assert dev.screen == "PSBT_OVERVIEW", dev.text()
    dev.wait(200)   # past the fade-in
    signed, _ = review_and_sign(dev)
    assert len(signed.inputs[0].partial_sigs) == 1
    assert dev.screen == "WALLET"


def test_demo_page_signs_the_demo_transaction(dev):
    """The landing page's hero offers a backup card and a transaction: the
    card (cards/, filled in by handwriting/make_card.py) holds the seed the
    transaction spends from. Its printed label, fingerprint and corners
    aren't words."""
    dev.tap("Scan")
    dev.show_page(FIRMWARE / "sim" / "samples" / "handwritten_page_demo.png")
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    dev.wait(200)   # past the fade-in
    dev.tap("Read")
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", ms=20000, what="the words to be read")
    assert "All 12 read" in dev.text(), dev.text()
    dev.wait(200)   # past the fade-in
    dev.tap("Matches my backup")
    dev.wait_for(lambda: dev.screen == "WALLET", what="the seed to load")
    sign_demo_transaction(dev)


def test_dim_light_reads_from_the_still(tmp_path):
    """In dim light the board averages frames into the still and cuts the
    strips from it, not from the noisy sharper bands (SIM_DIM: the sim does
    the same). From the plain 240 px still a few words stay unread, but none
    is read wrong: each word read is the demo seed's own, in its place."""
    seed = "happy gold fish swim round glass tank sign forget hello again satoshi".split()
    dev = Device(tmp_path, env={"SIM_DIM": "1"})
    try:
        dev.tap("Scan")
        dev.show_page(FIRMWARE / "sim" / "samples" / "handwritten_page_demo.png")
        dev.wait(300)
        dev.shutter()
        dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
        dev.wait(200)   # past the fade-in
        dev.tap("Read")
        dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", ms=20000, what="the words to be read")
        texts = dev.texts()
        end = next(i for i, t in enumerate(texts) if t.startswith("Fix word"))
        listed = texts[end - 12:end]   # the 12 slots, just before "Fix word n"
        assert all(w == "?" or w in seed for w in listed) and len(listed) == 12, dev.text()
        assert sum(w == "?" for w in listed) <= 4, dev.text()
        assert all(w in ("?", s) for w, s in zip(listed, seed)), dev.text()
    finally:
        dev.close()


def test_wrong_word_elsewhere_gets_no_checksum_offer_on_the_last(dev):
    """The last word read for sure means a misread sits somewhere else: no
    word that fits the checksum is offered for it, or taking the offer would
    turn one wrong word into a valid seed with two."""
    dev.tap("Scan")
    dev.show_page(FIRMWARE / "sim" / "samples" / "handwritten_page_demo.png")
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    dev.wait(200)   # past the fade-in
    dev.tap("Read")
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", ms=20000, what="the words to be read")
    assert "All 12 read" in dev.text(), dev.text()
    assert "valid seed" in dev.text(), dev.text()
    dev.wait(200)   # past the fade-in
    dev.tap("round")
    dev.wait_for(lambda: dev.screen == "PAGE_WORD", what="word 5 to open")
    dev.tap("Change")
    type_words(dev, "rough")
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", what="the list to come back")
    assert "valid seed" not in dev.text(), dev.text()
    for _ in range(3):
        dev.scroll_down()
        dev.wait(500)
    dev.tap("satoshi")
    dev.wait_for(lambda: dev.screen == "PAGE_WORD", what="word 12 to open")
    dev.wait(500)   # the suggestion runs on a timer
    assert dev.screen == "PAGE_WORD"
    assert "This one fits the checksum:" not in dev.text(), dev.text()


def test_demo_seedqr_signs_the_demo_transaction(dev):
    dev.tap("Scan")
    dev.show(Image.open(FIRMWARE / "sim" / "samples" / "demoseed_happy_gold_fish_12word.png").convert("L"))
    dev.wait_for(lambda: dev.screen == "WALLET", what="the seed to load")
    sign_demo_transaction(dev)



def test_too_many_marks_asks_for_more_light(dev, tmp_path):
    """Dozens of boxes (in dim light noise reads as ink) are no seed:
    Scan seed asks for more light instead."""
    from PIL import ImageDraw
    page = Image.new("L", (1400, 1800), 225)
    draw = ImageDraw.Draw(page)
    for r in range(10):
        for c in range(5):   # 50 short words of three letter-sized strokes
            x, y = 120 + c * 250, 160 + r * 150
            for k in range(3):
                draw.rectangle([x + k * 40, y, x + k * 40 + 18, y + 60], fill=40)
    path = tmp_path / "crowded.png"
    page.save(path)
    dev.tap("Scan")
    dev.show_page(path)
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: "More light, fill the view" in dev.texts(), ms=8000, what="the tip")
    assert dev.screen == "SCAN_SEED", dev.text()
    dev.screenshot("crowded.ppm")

    dev.show_page(PAGE)   # a real page: read as before
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: dev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
