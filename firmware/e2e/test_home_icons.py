"""Home's crossed-out Wi-Fi, Bluetooth and USB icons answer a tap: the goldfish
says why in a bubble over its head, for three seconds. A tap on the goldfish
itself opens the screensaver."""

WIFI = ["No Wi-Fi chip.", "Still no Wi-Fi.", "I checked. No chip.", "No Wi-Fi. Just water."]
BLUETOOTH = ["No Bluetooth chip.", "Bluetooth? I blow bubbles.", "Nothing to pair with.", "Still no Bluetooth."]
USB = ["Power only, please.", "Power bank? Yummy.", "A wall charger works too.", "Your cable. Your call."]


def tap_icon(dev, name):
    """Wi-Fi and Bluetooth are icon labels; the USB picture sits 20px right of Bluetooth."""
    if name != "USB":
        return dev.tap_icon(name)
    bt = dev._find("label", "{BT_OFF}")
    dev.cmd("tap %d %d" % ((bt.x1 + bt.x2) // 2 + 20, (bt.y1 + bt.y2) // 2))


def test_each_icon_says_its_fact_then_its_own_lines(dev):
    for name, lines in (("WIFI_OFF", WIFI), ("BT_OFF", BLUETOOTH), ("USB", USB)):
        for line in lines + lines[1:2]:   # after the last line, round again without the fact
            tap_icon(dev, name)
            assert line in dev.texts(), dev.text()
    assert dev.screen == "HOME"


def test_the_bubble_goes_after_three_seconds(dev):
    tap_icon(dev, "WIFI_OFF")
    dev.wait(2000)
    assert WIFI[0] in dev.texts()
    dev.wait(1500)
    assert WIFI[0] not in dev.texts(), dev.text()
    assert "Sign and forget." in dev.texts()


def test_home_forgets_where_it_was(dev):
    tap_icon(dev, "WIFI_OFF")
    tap_icon(dev, "WIFI_OFF")
    dev.tap("Enter words")
    dev.back()
    assert dev.screen == "HOME"
    tap_icon(dev, "WIFI_OFF")
    assert WIFI[0] in dev.texts(), dev.text()


def test_tapping_the_goldfish_opens_the_screensaver(dev):
    name = dev._find("label", "goldfish")
    dev.cmd("tap %d %d" % ((name.x1 + name.x2) // 2, name.y1 - 30))   # the logo, above its name
    dev.wait(2500)
    assert "Blub." in dev.texts(), dev.text()   # the swimming fish's first thought
    dev.tap("Scan")   # any tap only closes it
    assert dev.screen == "HOME"
    assert "Blub." not in dev.texts()
