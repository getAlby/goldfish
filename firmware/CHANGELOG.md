# Goldfish changelog

What changed in each firmware release, and how soon to update. A release's
section here becomes the top of its GitHub release, and Dove's firmware update
links to that page. `.github/workflows/release.yml` refuses a `v*` tag that has
no `## <tag>` section or no **Update:** line in it.

**Update:** says how soon to flash it:

- **now**: fixes a problem that could cost you coins or give away your seed.
  Don't sign with an older version.
- **recommended**: stricter checks or fixes worth having soon.
- **when you like**: new features and polish; your current version is fine.

Write changes as you merge them under `## Unreleased`; at release, rename it to
the tag and date and start a new empty `## Unreleased`.

## Unreleased

- **Scan seed** takes a Compact SeedQR only from a QR in byte mode, as
  SeedSigner does, so a short QR in number or capital-letter mode is no longer
  mistaken for a seed.
- **Camera**: the one in Waveshare's kit shows its picture the right way up. If
  another camera shows it upside down, tap the rotate button on the scan screen.
- **Signed QR** has no caption under it.

## v0.4.0 · 3 December 2026

**Update: recommended.** Review refuses one more kind of hidden payment, and
Verify address no longer mixes up single-key and multisig wallets.

- **Child seed** can sign right away: Use it swaps your seed for the child, so
  there are no words to write down. Export hands it to another wallet as its
  words or a QR.
- **Review** refuses a payment to a script that has no address, since it
  couldn't show you where the coins go.
- **Verify address** doesn't verify a single-key address while a multisig
  wallet is loaded.
- **Multisig**: a descriptor nested deeper than `wsh(sortedmulti(` is refused
  before it's parsed.
- **Scan**: the scanned QR's data is wiped after use.
- **Scan seed** reads written rows that blur runs together.

## v0.3.0 · 1 December 2026

**Update: recommended.** Review is stricter when you spend more than one coin
or pay change to an odd place, and the seed is wiped more thoroughly on Forget.

- **Review**: spending more than one coin needs each coin's previous
  transaction, so false amounts can't hide a fee. Change past where a wallet
  app looks is shown with a warning and its path; change in another account is
  refused. Inputs mixing mainnet and testnet are refused.
- **Multisig** has its own screen in Wallet options: load a wallet, show your
  key, or leave it.
- **Scan QR** zooms in when you tap the picture, so a descriptor printed on
  paper reads too.
- **Typing words and passphrases** is easier to get right: keys act when you
  lift your finger, Back keeps the word you entered, and a passphrase has Clear.
- **Scan seed** reads in dimmer light.
- **Forget** also wipes the last QR shown and freed screen memory.
- **Buttons** no longer shrink while pressed, which could freeze the device.

## v0.2.0 · 30 November 2026

**Update: recommended.** Handles some malformed QR codes safely (found by
fuzzing), and reads handwritten backups far better.

- **Load a seed** reads your handwritten backup first: hold the page up to the
  camera and keep still. One scan screen takes a SeedQR or written words; a
  shutter button takes the picture when you're ready, and in dim light it asks
  for more light.
- **New seed** spots dice rolls or coin flips that look made up and asks if you
  really rolled them.
- **Bigger transactions**: up to 16 outputs and 16 KB; Review flags a fee that
  looks too high, and says why when it can't sign and what to change.
- **Signed QR** fills the screen on tap at the lowest brightness, so a webcam
  reads it in a dim room.
- **Keyboards** show the key under your finger above it.
- **Scan** handles some malformed QR codes safely, found by fuzzing.
- **Blub.** Leave Goldfish alone for a minute and the goldfish comes out for a
  swim.

## v0.1.0 · 23 November 2026

**Update: when you like.** The first release.

- Sign single-sig and 2-of-3 multisig transactions from QR codes; the seed
  lives in memory only.
- New seeds from dice, coin flips or words drawn from a hat; backups as a
  SeedQR card or as words; passphrases, child seeds (BIP-85), amounts in ₿, and
  Verify address.
