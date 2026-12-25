"""Haller-2 lite reading a written page (haller/README.md), in the simulator
built with it (env sim_haller). Scan seed takes the still as usual; Haller
then reads the whole page from that one picture, in memory the signer lends
it, and its words go to the same Check words list as the word reader's. The
screen says "Verified" only when the fingerprint written on the page is the
words' own, and that the check is optional only when the Word Check Code
written there is too; the checksum alone gives no green, and the ticks beside
the words are green only when the check is optional. When Haller reads no seed,
or the page needs more memory than the device has, the screen says so and
offers to type the words.

The simulator gives the reading its picture as the board will: the camera's
color JPEG (YCbCr 4:2:2, made by the simulator), re-encoded once as a gray
JPEG of quality 90 with restart markers (src/haller/jpeg_regray.c), decoded a
band of rows at a time. A JPEG is not the raw picture, so a page can
read differently from it: the tests of the screens that need a given reading
take the raw picture (SIM_HALLER_PICTURE=whole), and one test checks that
the rows of the JPEG give the same reading as the JPEG decoded whole.

The pages are synthetic test seeds (sim/samples/README.md). Never real funds.
For the "Verified" path, HALLER_REGRESSION_DIR names a checkout's
tests/handwriting_regression of haller-project/seedsigner-haller (synthetic
pages, MIT): without it that test is skipped.
"""
import os
import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

import device
from device import FIRMWARE, Device
from flows import type_words
from test_written_words import sign_demo_transaction

HALLER_BINARY = FIRMWARE / ".pio/build/sim_haller/program"
SAMPLES = FIRMWARE / "sim" / "samples"
DEMO_SEED = "happy gold fish swim round glass tank sign forget hello again satoshi".split()
PAGE_SEED = ("calm scene merit capable noble great task reject also fury media vendor kiwi leaf census when skate "
             "canal obvious page ball certain unable test").split()


@pytest.fixture(scope="module", autouse=True)
def haller_simulator():
    """Build the simulator with Haller (it downloads and checks the weights the first time)."""
    subprocess.run(["pio", "run", "-e", "sim_haller", "-s"], cwd=FIRMWARE, check=True)
    assert HALLER_BINARY.exists()


@pytest.fixture
def hdev(tmp_path, monkeypatch, request):
    """A signer built with Haller, freshly plugged in."""
    monkeypatch.setattr(device, "BINARY", HALLER_BINARY)
    envs = getattr(request, "param", None) or {}
    d = Device(tmp_path, env=envs)
    yield d
    if getattr(request.node, "rep_call", None) is not None and request.node.rep_call.failed:
        d.screenshot("failure.ppm").save(FIRMWARE / "e2e" / ("failure_%s.png" % request.node.name))
    d.close()


def read_page(dev, page):
    """Hold the page still on Scan seed, tap the shutter, and wait until Haller has read it."""
    dev.tap("Scan")
    assert dev.screen == "SCAN_SEED"
    dev.show_page(page)
    dev.wait(300)
    dev.shutter()
    dev.wait_for(lambda: dev.screen not in ("SCAN_SEED", "PAGE_READING"), ms=30000, what="Haller to read the page")
    dev.wait(200)   # past the fade-in


def leave_words(dev):
    """Back on Check words, which asks first: the words read are dropped."""
    dev.back()
    dev.tap("Discard")
    dev.wait_for(lambda: dev.screen == "ENTER_WORDS", what="the keyboard")


GREEN = [int(c, 16) for c in re.search(r"\bGREEN = LV_COLOR_MAKE\((0x\w+), (0x\w+), (0x\w+)\)",
                                      (FIRMWARE / "src/app/theme.cpp").read_text()).groups()]


def shows_green(dev):
    """Any pixel of the theme's green, as the 16-bit screen renders it."""
    want = tuple(c >> s for c, s in zip(GREEN, (3, 2, 3)))
    img = dev.screenshot().convert("RGB")
    return any(tuple(c >> s for c, s in zip(px, (3, 2, 3))) == want for _, px in img.getcolors(1 << 16))


def assert_not_verified(dev):
    text = dev.text()
    assert "valid seed" not in text and "Verified:" not in text and "optional" not in text, text
    assert "{CHECK}  " not in text and not shows_green(dev), text


def ticks(dev):
    """The colour of the tick at the right of each word row in view: True if green."""
    want = tuple(c >> s for c, s in zip(GREEN, (3, 2, 3)))
    img = dev.screenshot().convert("RGB")
    out = []
    for w in dev.widgets():
        if w.kind != "label" or w.text not in DEMO_SEED + ["hard"] or not w.on or w.y2 > 256:
            continue   # not a word row, or one cut off by the bottom button
        box = img.crop((w.x2 - 40, w.y1 + 6, w.x2 - 10, w.y2 - 6))
        colors = [px for _, px in box.getcolors(1 << 16)]
        assert len(colors) > 1, "no mark beside %s:\n%s" % (w.text, dev.text())
        out.append(any(tuple(c >> s for c, s in zip(px, (3, 2, 3))) == want for px in colors))
    assert len(out) >= 3, dev.text()
    return out


def test_demo_card_is_read_whole_and_checked(hdev):
    """The landing page's card: all 12 words from one picture, no "Words
    found" step. Its fingerprint is written one digit per box, which Haller
    doesn't read: not verified, so the list asks for every word to be checked,
    and the seed loads only on "Matches my backup"."""
    read_page(hdev, SAMPLES / "handwritten_page_demo.png")
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    text = hdev.text()
    assert "All 12 read" in text, text
    assert "Not verified: check each word" in text, text
    assert_not_verified(hdev)   # the checksum passes: that alone is no green
    assert [w for w in DEMO_SEED[:4] if w in hdev.texts()] == DEMO_SEED[:4], text
    hdev.tap("Matches my backup")
    hdev.wait_for(lambda: hdev.screen == "WALLET", what="the seed to load")
    sign_demo_transaction(hdev)


WHOLE = {"SIM_HALLER_PICTURE": "whole"}   # the raw picture, not the JPEG


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_24_word_page_one_word_to_fix(hdev):
    """A 24-word page: Haller reads 23 words right and one wrong (word 12),
    each shown as read (amber: not sure). The checksum catches the wrong one;
    once the user fixes it the seed is valid."""
    read_page(hdev, SAMPLES / "handwritten_page.png")
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert "Invalid checksum" in hdev.text(), hdev.text()
    assert "?" not in hdev.texts(), hdev.text()   # every word is shown as read
    for _ in range(8):   # down the list to word 12
        if any(w.text == "ice" and w.on for w in hdev.widgets()):
            break
        hdev.scroll_down()
        hdev.wait(300)
    hdev.tap("ice")
    hdev.wait_for(lambda: hdev.screen == "PAGE_WORD", what="word 12 to open")
    assert "Word 12 of 24" in hdev.text(), hdev.text()
    hdev.tap("Change")
    type_words(hdev, "vendor")
    hdev.wait_for(lambda: hdev.screen == "PAGE_REVIEW", what="the list to come back")
    assert "24 words" in hdev.text(), hdev.text()
    assert "Not verified" in hdev.text(), hdev.text()
    assert_not_verified(hdev)
    hdev.tap("Matches my backup")
    hdev.wait_for(lambda: hdev.screen == "WALLET", what="the seed to load")


@pytest.mark.parametrize("hdev", [{"SIM_STILL_ROOM": "65536"}], indirect=True)
def test_not_enough_memory_offers_typing(hdev):
    """A camera frame smaller than the board's (SIM_STILL_ROOM): the page
    doesn't fit, Haller stops cleanly, and the screen says so and offers to
    type the words."""
    read_page(hdev, SAMPLES / "handwritten_page.png")
    assert hdev.screen == "PAGE_FOUND", hdev.text()
    assert "needs more memory" in hdev.text(), hdev.text()
    hdev.tap("Type words")
    hdev.wait_for(lambda: hdev.screen == "ENTER_WORDS", what="the keyboard")


def test_no_seed_offers_typing(hdev, tmp_path):
    """The shutter on a blank sheet: no seed found, and the way to type the
    words instead, or to retake."""
    blank = tmp_path / "blank.png"
    Image.new("L", (640, 480), 200).save(blank)
    hdev.tap("Scan")
    hdev.show_page(blank)
    hdev.wait(300)
    hdev.shutter()
    hdev.wait_for(lambda: hdev.screen not in ("SCAN_SEED", "PAGE_READING"), ms=30000, what="the reading to end")
    assert hdev.screen == "PAGE_FOUND", hdev.text()
    assert "Not read" in hdev.text(), hdev.text()
    hdev.wait(200)
    hdev.tap("{CAMERA}")
    hdev.wait_for(lambda: hdev.screen == "SCAN_SEED", what="the camera again")


# A clean page of DEMO_SEED drawn for the test, with lines under the words: the
# seed's own fingerprint and Word Check Code, and others that aren't.
FINGERPRINT, OTHER_FINGERPRINT = "963EE9D9", "9B03D1A6"
CODE, OTHER_CODE = "THM HZQ", "THM HZR"


def page_with(tmp_path, *lines):
    page = Image.new("L", (1280, 960), 225)
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(68)
    for i, word in enumerate(DEMO_SEED):
        draw.text((110 + 600 * (i // 6), 90 + 105 * (i % 6)), "%d. %s" % (i + 1, word.upper()), fill=25, font=font)
    for i, line in enumerate(lines):
        draw.text((330, 740 + 110 * i), line, fill=25, font=font)
    path = tmp_path / "page.png"
    page.save(path)
    return path


def change_first_word(dev, to="hard", shown="happy"):
    dev.tap(shown)
    dev.wait_for(lambda: dev.screen == "PAGE_WORD", what="word 1 to open")
    dev.tap("Change")
    type_words(dev, to)
    dev.wait_for(lambda: dev.screen == "PAGE_REVIEW", what="the list to come back")


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_matching_fingerprint_verifies_and_still_asks_to_check(hdev, tmp_path):
    read_page(hdev, page_with(tmp_path, FINGERPRINT))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    text = hdev.text()
    assert "Verified: " + FINGERPRINT.lower() in text, text
    assert "Still check each word" in text and "optional" not in text, text
    assert shows_green(hdev)   # the status
    assert not any(ticks(hdev)), "green ticks while each word is still to be checked"
    change_first_word(hdev)
    assert "Not verified: check each word" in hdev.text() or "Invalid checksum" in hdev.text(), hdev.text()
    assert_not_verified(hdev)


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_other_fingerprint_is_not_verified(hdev, tmp_path):
    read_page(hdev, page_with(tmp_path, OTHER_FINGERPRINT))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert_not_verified(hdev)
    assert "Fingerprint differs: check all" in hdev.text(), hdev.text()


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_matching_code_makes_the_check_optional(hdev, tmp_path):
    read_page(hdev, page_with(tmp_path, CODE, FINGERPRINT))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert "Word Check OK: review optional" in hdev.text(), hdev.text()
    assert "Verified: " in hdev.text(), hdev.text()
    assert all(ticks(hdev)), "the check is optional: green ticks"
    change_first_word(hdev)
    assert_not_verified(hdev)


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_code_without_fingerprint_is_not_verified(hdev, tmp_path):
    read_page(hdev, page_with(tmp_path, CODE))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert_not_verified(hdev)


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
@pytest.mark.parametrize("code", [False, True], ids=["fingerprint", "word_check"])
def test_word_put_back_is_verified_again(hdev, tmp_path, code):
    """"Verified" is about the list as it stands: the fingerprint of the page
    is that of these words again once the changed word is put back."""
    read_page(hdev, page_with(tmp_path, *([CODE] if code else []), FINGERPRINT))
    change_first_word(hdev)
    assert_not_verified(hdev)
    change_first_word(hdev, to="happy", shown="hard")
    text = hdev.text()
    assert "Verified: " + FINGERPRINT.lower() in text, text
    assert ("Word Check OK: review optional" if code else "Still check each word") in text, text
    marks = ticks(hdev)
    assert not marks[0], "a typed word has no green tick"
    assert all(marks[1:]) if code else not any(marks), marks


@pytest.mark.parametrize("hdev", [{"SIM_HALLER_PICTURE": "none"}], indirect=True)
def test_own_word_reader_gets_no_green(hdev):
    """A build with Haller where the platform has no picture for it: the
    signer's own word reader reads, and the list vouches for nothing."""
    hdev.tap("Scan")
    hdev.show_page(SAMPLES / "handwritten_page_demo.png")
    hdev.wait(300)
    hdev.shutter()
    hdev.wait_for(lambda: hdev.screen == "PAGE_FOUND", ms=8000, what="the words to be found")
    hdev.wait(200)
    hdev.tap("Read")
    hdev.wait_for(lambda: hdev.screen == "PAGE_REVIEW", ms=30000, what="the words to be read")
    hdev.wait(200)
    text = hdev.text()
    assert "All 12 read" in text and "Not verified: check each word" in text, text
    assert_not_verified(hdev)
    assert not any(ticks(hdev))


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_next_page_keeps_nothing_of_a_verified_one(hdev, tmp_path):
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    read_page(hdev, page_with(tmp_path / "first", CODE, FINGERPRINT))
    assert "Word Check OK: review optional" in hdev.text(), hdev.text()
    leave_words(hdev)
    hdev.wait(200)
    hdev.back()
    hdev.wait(200)
    read_page(hdev, page_with(tmp_path / "second"))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert "Not verified: check each word" in hdev.text(), hdev.text()
    assert_not_verified(hdev)
    assert not any(ticks(hdev))


REGRESSION = os.environ.get("HALLER_REGRESSION_DIR")


@pytest.mark.skipif(not REGRESSION, reason="HALLER_REGRESSION_DIR not set")
@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_fingerprint_on_the_page_verifies(hdev):
    """A synthetic page of Haller's regression cases with the fingerprint
    written after the last word: the list says the fingerprint matches, while
    the words are those read. The user still confirms them; changing a word
    takes "Verified" away."""
    read_page(hdev, Path(REGRESSION) / "images" / "s-fingerprint-after-last-word.jpg")
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert "Verified: " in hdev.text(), hdev.text()
    assert "Matches my backup" in hdev.texts(), hdev.text()
    first = next(t for t in hdev.texts() if t in ("gas",))
    hdev.tap(first)
    hdev.wait_for(lambda: hdev.screen == "PAGE_WORD", what="word 1 to open")
    hdev.tap("Change")
    type_words(hdev, "glass")
    hdev.wait_for(lambda: hdev.screen == "PAGE_REVIEW", what="the list to come back")
    assert "Verified" not in hdev.text(), hdev.text()


def test_jpeg_rows_read_as_the_decoded_picture(tmp_path, monkeypatch, capfd):
    """The reading from the JPEG's rows (a band of 32 rows, decoded as the
    engine asks for them) is the reading of the same JPEG decoded whole, bit
    for bit; the JPEG is held in the UR decoder's memory and the band in the
    LVGL pool. The gray JPEG is the camera's JPEG re-encoded, in one pass,
    with a work block of at most 13 KB."""
    monkeypatch.setattr(device, "BINARY", HALLER_BINARY)
    results = {}
    for mode in ("jpeg", "decoded"):
        (tmp_path / mode).mkdir()
        d = Device(tmp_path / mode, env={"SIM_HALLER_PICTURE": mode})
        try:
            read_page(d, SAMPLES / "handwritten_page.png")
            assert d.screen == "PAGE_REVIEW", d.text()
        finally:
            d.close()
        err = capfd.readouterr().err
        results[mode] = re.findall(r"haller: error 0 .* result ([0-9a-f]{8})", err)
        if mode == "jpeg":
            m = re.search(r"haller: picture jpeg 480x360 jpeg (\d+) q90 band (\d+) rows decoded (\d+)", err)
            assert m, err
            assert 0 < int(m[1]) <= 41884 and int(m[2]) == 32 * 480 and int(m[3]) > 360, m[0]
            m = re.search(r"haller: re-encode work (\d+) \(state \d+, decoder \d+, band (\d+)\) of (\d+)", err)
            assert m and 0 < int(m[1]) <= int(m[3]) <= 13 * 1024 and int(m[2]) == 8 * 480, err
    assert len(results["jpeg"]) == 1 and results["jpeg"] == results["decoded"], results


def test_larger_cache_changes_only_the_work(tmp_path, monkeypatch, capfd):
    """The reading's cache of network outputs is every scan buffer after the
    JPEG (ScanBuffers in ui.cpp), not only the preview as before: the same
    reading, bit for bit, with the network run no more often, and the JPEG
    left intact until the word pictures are cut from it."""
    monkeypatch.setattr(device, "BINARY", HALLER_BINARY)
    reports = {}
    for name, env in (("preview", {"SIM_HALLER_PREVIEW_MEMO": "1"}), ("loan", {})):
        (tmp_path / name).mkdir()
        d = Device(tmp_path / name, env=env)
        try:
            read_page(d, SAMPLES / "handwritten_page.png")
            assert d.screen == "PAGE_REVIEW", d.text()
            words = d.texts()
        finally:
            d.close()
        err = capfd.readouterr().err
        m = re.search(r"haller: error 0 .* result ([0-9a-f]{8}) memo \d+/(\d+) .* reader runs (\d+) columns (\d+)", err)
        j = re.search(r"haller: picture jpeg 480x360 jpeg (\d+) ", err)
        assert m and j, err
        reports[name] = (m[1], int(m[2]), int(m[3]), int(m[4]), int(j[1]), words)
    preview, loan = reports["preview"], reports["loan"]
    assert preview[0] == loan[0] and preview[5] == loan[5], reports   # the reading, and the list with its word pictures
    assert preview[1] <= 43200 < loan[1], reports
    assert 0 < loan[2] <= preview[2] and loan[3] <= preview[3], reports
    with capfd.disabled():
        print("cache bytes %d -> %d, reader runs %d -> %d, columns %d -> %d (JPEG %d B)"
              % (preview[1], loan[1], preview[2], loan[2], preview[3], loan[3], loan[4]))


# 24 long words in capitals (the last one fits the checksum): more columns of word pictures than the store holds at full size
WIDE_SEED = ("abstract announce bachelor category congress cupboard decorate dinosaur disorder electric "
             "envelope exercise festival hospital indicate interest marriage midnight multiply ordinary "
             "position priority question sentence").split()


STRIP = (24, 64, 216, 96)   # where a word's screen shows its picture


def shape(img):
    """The ink of a picture of a dark word on light paper, cut to its edges, at a fixed size, zero mean, norm 1."""
    img = img.convert("L")
    dark, light = img.getextrema()
    if light - dark < 60:
        return None
    box = img.point(lambda v: 255 if v < (dark + light) / 2 else 0).getbbox()
    v = img.crop(box).resize((96, 16), Image.BILINEAR).tobytes()
    mean = sum(v) / len(v)
    norm = sum((x - mean) ** 2 for x in v) ** 0.5
    return [(x - mean) / norm for x in v]


def test_each_word_shows_its_own_picture(hdev, tmp_path):
    """Check words shows each word its own picture, whole, on a page whose pictures would not all fit at full size."""
    font, page = ImageFont.load_default(58), Image.new("L", (1280, 960), 225)
    draw, drawn = ImageDraw.Draw(page), []
    for i, word in enumerate(WIDE_SEED):
        x, y = 40 + 630 * (i // 12), 30 + 76 * (i % 12)
        draw.text((x, y), "%d." % (i + 1), fill=25, font=font)
        draw.text((x + 110, y), word.upper(), fill=25, font=font)
        alone = Image.new("L", (640, 100), 225)
        ImageDraw.Draw(alone).text((20, 10), word.upper(), fill=25, font=font)
        drawn.append(shape(alone))
    page.save(tmp_path / "page.png")
    read_page(hdev, tmp_path / "page.png")
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    wrong = []
    for i, word in enumerate(WIDE_SEED):
        for _ in range(12):
            if any(w.text == word and w.on and w.y2 < 250 for w in hdev.widgets()):
                break
            hdev.cmd("drag 120 200 120 130")
            hdev.wait(300)
        hdev.tap(word)
        hdev.wait_for(lambda: hdev.screen == "PAGE_WORD", what="word %d to open" % (i + 1))
        hdev.wait(300)
        assert "Word %d of 24" % (i + 1) in hdev.text(), hdev.text()
        shown = shape(hdev.screenshot("word.ppm").crop(STRIP))
        like = [sum(a * b for a, b in zip(shown, d)) for d in drawn] if shown else [0] * 24
        best = like.index(max(like))
        if best != i or like[i] < 0.75:
            wrong.append("%d %s: %s" % (i + 1, word, "%.2f, most like %s" % (like[i], WIDE_SEED[best]) if shown else "no picture"))
        hdev.back()
        hdev.wait_for(lambda: hdev.screen == "PAGE_REVIEW", what="the list to come back")
        hdev.wait(300)
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize("hdev", [WHOLE], indirect=True)
def test_code_one_letter_wrong_keeps_the_check(hdev, tmp_path):
    read_page(hdev, page_with(tmp_path, OTHER_CODE, FINGERPRINT))
    assert hdev.screen == "PAGE_REVIEW", hdev.text()
    assert "Verified: " in hdev.text(), hdev.text()
    assert "Still check each word" in hdev.text() and "optional" not in hdev.text(), hdev.text()
