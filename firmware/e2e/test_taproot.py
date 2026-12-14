"""Taproot single-sig (BIP-86), end to end: the signer shows its taproot key
when Address type says so, the wallet app makes a tr() wallet from it, and
the signer checks its bc1p addresses and signs its transactions by the key
path, which embit checks on its own.

All seeds here are public test seeds. Never real funds.
"""
from flows import back_to, connect_wallet, load_by_words, review_and_sign, verify_address
from hostwallet import Seed, Wallet, psbt_parts

MNEMONIC = "crew marble private differ race truly blush basket crater affair prepare unique"
STRANGER = Seed("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")


def taproot_wallet(dev):
    load_by_words(dev, MNEMONIC)
    fingerprint, path, key = connect_wallet(dev, taproot=True)
    assert (fingerprint, path) == (Seed(MNEMONIC).fingerprint, "86h/1h/0h")
    assert key == Seed(MNEMONIC).key("86h/1h/0h")   # the key embit derives from the same words
    return Wallet.taproot(key)


def test_taproot_key_to_signed_transaction(dev):
    wallet = taproot_wallet(dev)

    result = verify_address(dev, wallet.address(4))
    assert "Address verified" in result and "RECEIVE #4" in result
    result = verify_address(dev, wallet.address(1, change=True))
    assert "Address verified" in result and "CHANGE #1" in result

    # Two coins and no previous transactions: a taproot signature commits to
    # every input's amount, so none are needed.
    coins = [wallet.fund(4, 150_000), wallet.fund(0, 40_000, change=True)]
    stranger = Wallet.singlesig(STRANGER.key("84h/1h/0h")).address(0)
    psbt = wallet.create_psbt(coins, [(stranger, 120_000)], fee=600, change_index=2, previous_tx=False)
    dev.tap("Scan QR")
    dev.scan_animated(psbt_parts(psbt))
    assert dev.screen == "PSBT_OVERVIEW", dev.text()
    signed, seen = review_and_sign(dev)
    overview, pay, change, confirm = seen
    assert all(amount in overview for amount in ("₿120,000", "₿600", "₿69,400"))
    assert "YOUR CHANGE" in change and "= " + wallet.address(2, change=True) in change
    assert "CHANGE ADDRESS #2" in change

    wallet.combine(psbt, signed)
    assert wallet.signers(psbt) == {Seed(MNEMONIC).fingerprint}
    wallet.finalize(psbt)
    assert dev.screen == "WALLET"


def test_address_type_asks_first_and_native_segwit_stays_default(dev):
    """Native SegWit is the default; switching asks, since the other key is
    another wallet; and the multisig key is BIP-48 either way."""
    load_by_words(dev, MNEMONIC)
    fingerprint, path, _ = connect_wallet(dev)
    assert path == "84h/1h/0h"
    dev.tap("Wallet options")
    dev.scroll_down()
    assert "Native SegWit" in dev.texts()
    dev.tap("Address type")
    dev.tap("Taproot")
    assert "Switch to Taproot?" in dev.text()
    dev.tap("Cancel")
    assert dev.screen == "ADDRESS_TYPE", dev.text()
    back_to(dev, "WALLET")
    _, path, _ = connect_wallet(dev, taproot=True)
    assert path == "86h/1h/0h"
    _, path, _ = connect_wallet(dev, multisig=True)
    assert path == "48h/1h/0h/2h"
