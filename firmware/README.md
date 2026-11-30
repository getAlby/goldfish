# RP2350 signer firmware

Firmware for a stateless, camera-based Bitcoin signer on the Waveshare
RP2350-Touch-LCD-2 (RP2350A, 16MB flash, 2" 240×320 touch screen, OV5640
camera connector). The board has no Wi-Fi or Bluetooth hardware.

Status: early. Seed loading (written words, typed words or a SeedQR), BIP-39 passphrases, new seeds, xpub export and
PSBT review/signing (single-sig and multisig) work in the simulator. On the board, the camera reads seed, descriptor and animated PSBT QRs, and a
2-of-3 multisig with Sparrow 2.5.2 on signet was set up, signed and broadcast, and single-sig
transactions have been signed with Sparrow, on mainnet too. Not for real funds.

![Seed flow in the simulator](docs/screens/flow.png)
![Transaction flow in the simulator](docs/screens/flow_psbt.png)
![Verify address in the simulator](docs/screens/flow_verify.png)
![New seed in the simulator](docs/screens/flow_new_seed.png)
![Enter words and back up as QR in the simulator](docs/screens/flow_restore_backup.png)
![Multisig in the simulator](docs/screens/flow_multisig.png)

## How it works

Seeds come in as a photo of the written words (experimental, below), as
typed BIP39 words, as a SeedQR (Standard or Compact, 12 or 24 words, the
format SeedSigner uses), or are made on the device. A BIP-39 passphrase can be added after loading.
The seed lives in RAM only: Forget seed or unplugging removes it.

1. Home: Scan (written words, or a SeedQR), Enter words, or New seed. The top left corner shows Wi-Fi,
   Bluetooth and USB crossed out: the board has no radio, and the firmware has
   no USB stack, so USB-C is power only (until Restart into the bootloader, see Flash).
2. Wallet: the home screen once a seed is loaded, shaped like Home: the logo,
   "Ready to sign", and the fingerprint to check against your wallet app (with
   a chip for a passphrase or a multisig wallet). A fingerprint icon marks the
   fingerprint on every screen that shows one. Scan QR for everyday use, and
   Wallet options for the rest:
   Connect wallet and Back up as QR, then Passphrase, Child seed and Network,
   then Forget seed on its own; the list scrolls
3. Scan QR: one scanner for a transaction to sign, an address to verify, or a
   multisig descriptor; the device tells them apart by their format
4. Connect wallet (the Watch-only wallet screen): shows the native segwit xpub as
   `[fingerprint/84h/0h/0h]zpub…`, the same static format SeedSigner exports,
   readable by Sparrow, with the start and end of the key under the QR. Tapping
   the QR shows everything in it: fingerprint, path and the whole key in groups
   of four. Network in Wallet options switches it to testnet
   (`[fingerprint/84h/1h/0h]vpub…`, shown in amber), which also serves signet and
   Mutinynet. The choice is kept in RAM, so every boot starts on mainnet. Signing and
   Verify address don't use it: they read the network from the PSBT or the address.
   "For a multisig wallet" switches to this seed's key for a multisig wallet,
   `[fingerprint/48h/0h/0h/2h]Zpub…` (BIP-48, native segwit; `48h/1h/0h/2h` and
   `Vpub…` on testnet), to add as a cosigner in the wallet app. Also RAM only
5. Verify address: Scan QR on a receive address (plain or `bitcoin:` URI) from your
   wallet app; the device checks the first 500 receive and 100 change
   addresses of this seed and says which one it is, or that it isn't yours;
   the amount a URI asks for (`amount=`) is shown too, or flagged if it isn't valid
6. Sign transaction: Scan QR on a PSBT (animated UR `crypto-psbt`, or a single
   base64 frame), review the amount, fee and change, check each output's
   address, slide to sign, then show the signed PSBT as an animated UR: 30-byte
   fragments (SeedSigner's size) in alphanumeric mode at ECC low, so each frame
   is a 33-module QR at 5 px a module, a new one every 250 or 350 ms in turn (a
   wallet sampling at a fixed period, like Sparrow every 200 ms, can't lock in
   step and keep catching the change). Tap the QR, or the full-screen
   button at the top right, to fill the screen:
   6 px modules (about 0.76 mm) on black, which a laptop webcam can focus on in
   a dim room; tap again to go back. After the
   plain fragments come fountain-coded mixes of them, as Sparrow and SeedSigner
   send, so a wallet that missed a frame doesn't wait a whole loop for it.
   In Sparrow, set the QR density to Low (in versions up to 2.2, the
   "Decrease Density" button; Sparrow remembers it): Medium and High codes are too dense
   for the camera's 240x180 picture, and their fragments (over 256 bytes)
   aren't accepted. A long press on the camera picture shows the scan speed:
   frames per second, QR codes decoded per second, and quirc's time per frame
   (average and slowest).
   A PSBT can be up to 16 KB in at most 128 fragments, and have up to 16
   outputs. At Sparrow's Low density (80-byte fragments) that makes about 10 KB:
   some 45 single-sig inputs, or 20 of a 2-of-3 multisig, with small previous
   transactions (Sparrow adds them whole, so a big one costs more). With
   larger fragments the heap signs up to about 65 single-sig inputs, or 30
   multisig ones. A bigger one is refused, as soon as its first part is read
   or when the signer runs out of memory, with what to do: select fewer coins
   in the wallet app to split it into smaller transactions.

Brightness: on any screen, drag down from the top edge for a panel with a
brightness slider (1 to 100%, finer at the dim end); tap below it or drag it
back up to close it. While it's open the screen stays at 10% or more, so a
setting too dark to see can always be undone; below 10% it applies on closing. In a dim room a webcam overexposes a QR at full
brightness: turn it down. Like everything else it's kept in RAM only:
full brightness again after unplugging.

Screensaver: a minute untouched on Home or Wallet and the goldfish swims
about, blowing the odd bubble and now and then thinking out loud ("Where was
I?"), with the backlight at 10% (or the setting, if lower), which also hides the fingerprint.
A tap brings the screen back at the set brightness and presses nothing.

Enter words restores from a words backup: type each word. It starts at 12
words; a 24-word backup taps "24 words" on the first word. The keyboard only offers letters that lead to a word and, on the last
word, only words with a valid checksum. The seed loads right away. "Shamir
share" on the first word takes a Shamir backup instead (below).

Experimental: Scan seed reads a handwritten backup (a seed's words, or a Shamir share's: see Shamir shares), on any paper (plain, ruled, a printed card; one or more
columns; numbered or not). A SeedQR is also read, as soon as it is in view. For written
words, fit the page in view and hold still: after about 4 seconds with no QR
finder pattern in view and at least 8 words found on the preview (checked at
most twice a second), the device
takes one picture. Under the preview sits a camera's shutter: while the view
holds still, "Hold still" shows over the preview and the shutter's ring fills;
moving starts it over, and a ring that fills on no words says "No words found
yet" until the view changes. For hands that can't hold still that long, a tap
on the shutter, or anywhere on the preview, takes the picture at once. A status
(a QR that isn't a seed, a picture that failed) takes the shutter's place until
the view moves. It
then takes one picture and finds the words (`src/app/page_reader.cpp`: the paper's
brightness, how dark the page's darkest strokes are (so a hard pencil or a thin pen
still counts as ink, in a washed-out picture too), the photo's tilt, ruled and margin lines erased, the letter height (the median
blob's, each blob counted by its ink, so a blurry still's camera grain doesn't
shrink it until real letters count as too tall), blobs of ink grouped into words, a row number joined to its word, the corners and edges of
a card or page on a dark table (and the table itself, darker bands on it
included) and a heading over the list (a printed card's
"FINGERPRINT" label, a title) left out, reading order by columns then rows, a column starting where several words start: columns are left-aligned, so a long word under the next column, a word broken into pieces, printed row numbers that stick to some words and not others, two words run together across a column, a title centred over the list and a fingerprint written above it move no word out of its slot), takes a second picture twice as sharp while you hold still (about
a second) and cuts each word's strip from it, where the word really is in that
later frame: around each word it is slid against the first picture, up to 6
preview pixels each way, and the best match wins (a hand moves between
frames, and the camera's two sizes needn't line up exactly). The first
picture is small and misses faint letters, most often at a word's ends, so
each word's box then grows along its row to the ink the sharper picture shows
within a row height of it (never into the next piece of the row: two pieces
of one word, or a row number found apart from its word, are left as they are).
Words found then
shows the first picture with each word boxed (amber: a gap where a word should
be) and how many there are, so a blurry, dark or badly framed picture is
retaken before the slow part; the camera is done by then. More than 40 found
is no seed (in dim light noise reads as ink and the rows break into dozens of
narrow boxes): no picture is taken, and Scan seed stays live with "More light,
fill the view" over the preview (if only the sharp still has that many, it
goes back there with the same line). Read reads each strip
as a whole word (`src/app/word_reader.cpp`: a small int8 network, 138k weights, trained on synthetic strips and words
from AI-generated photos of written seeds by `handwriting/train_words.py` and exported by `handwriting/export_words.py`;
see `handwriting/README.md`,
gives letter probabilities across the word; every BIP-39 word and its first 4
letters is scored by its best path through them, and the best is offered only
if it clearly beats the next).

Then Check words lists the words found, in order, with "?" where one couldn't
be read (a piece as narrow as a stray, kept for a short word that reaches up
and down like "day", is listed only if read, unless it sits where a word is
missing); such a word's screen still offers its best reading as a one-tap
"Best guess, if it matches" (in poor light the reader is often right but not
sure enough to fill it in itself). A word too faint to be found at all still gets its place: a column
whose rows skip one (or a shorter column next to longer ones) gets a "?" row
there, with that part of the photo as its picture, when the page has fewer
words than the backup. Tap a word to see its own picture from the photo and
change it, remove it (a heading, a passphrase line), or add a missing word
before it. The button at the bottom always names the next step (Fix word 7, Add
word 24) and becomes "Matches my backup" only once there are exactly 12 or 24
words with a valid checksum; nothing goes in without it. The last word is read
like the others, not forced to fit the checksum, since a checksum that doesn't
match is how a misread word further up shows; if it couldn't be read while all
other words are known, its screen offers the word that fits, read again from
its picture among only those, when one leads clearly. A last word that was read
(or typed) gets no such offer: the misread could be any word, and a word that
merely fits would make one wrong word a valid seed with two. Scan seed has a "Written
words instead?" link for anyone who points the QR scanner at paper. The
reader's own test (`handwriting/`, 175 words in 9 web photos of demo seeds,
put through the board's steps with the words filling the view) reads 49%,
none wrong, the rest left to fix (on 24-word pages the last strips often don't
fit in memory); real text that isn't a seed word is sometimes
read as one. The simulator, which does as the board does (the image file fitted into
240x180 and 480x360), reads 15 of the 24 words on its demo page. The board finds them on what its
preview shows (the middle 240x180 of each frame; the rows above and below were
never on screen), then switches the camera to 480x640 and takes that view in
bands of rows (it can't hold a whole one), as few as fit in the heap (up to
96 KB), keeping only each word's strip; the strips go where the first picture
was. On the board this is untested: the band capture, its timing and the
reading speed are unmeasured.

Passphrase (in Wallet options) opens a keyboard for a BIP-39 passphrase (the "25th word"):
letters, digits and all ASCII symbols, up to 64 characters, with a Show/Hide
switch. OK derives the key again ("Loading…" while it does) and
returns to Wallet with the fingerprint of seed plus passphrase, to check
against the wallet app. An empty passphrase removes it. The
device keeps only the derived key, not the passphrase; both go with Forget seed
or unplugging. Signing, Verify address, Connect wallet and Child seed
then all use the passphrase wallet. Back up as QR still writes the seed alone:
the passphrase is never part of a backup. Characters outside ASCII and a
passphrase QR aren't supported.

New seed is a tool: it makes a 12-word seed and its backup, but
doesn't load it. To use the seed, load it like any other (Scan QR or Enter
words). The device has no RNG of any kind, not even in tests: every bit
comes from the user and can be re-checked offline.

- A dice, coin or number key keeps its pressed colour for half a second after
  the finger lifts: the finger covers the key until then, and this shows which
  one registered.
- Dice: 50 rolls; coins: 128 flips (heads = 1). The input
  string is hashed with SHA256, same as SeedSigner and bitcoiner.guide/seed,
  so the result can be checked there.
- Draw words: e.g. from a box. Type the first 11 words, then flip a
  coin for each of the 7 free bits of the last word. The
  flips are the bits themselves, so the last word can be checked by hand.

Once the last roll or flip is in (not before: stats shown while typing nudge
people to "fix" their numbers), a few statistical tests look for rolls a
person made up (`src/app/entropy_check.cpp`). If one fires, "These rolls look
made up" offers Start over or "I really rolled these", which carries on as
usual. It's advice only: the seed is always the hash of exactly what was
typed. Each test gives a p-value, multiplied by the number of tests
(Bonferroni) and flagged below 0.01:

- Dice: the step from one roll to the next (mod 6) uneven, which catches
  counting and cycling; the same face again 2 to 12 rolls later too often for
  some gap (a repeating sequence); the same face twice in a row too often or
  too rarely (people avoid repeats); the longest run of one face too long
  (exact); face counts too uneven or too even (chi-square, both tails).
- Coins: heads and tails switching too often or too rarely, the same flip 2 to
  12 flips later too often, the longest run too long, heads too far from half.
- The last word's 7 flips under Draw words are too few to judge.

On fair input (200,000 simulated sequences per length, measured outside the
repo since it keeps no RNG) the warning shows for 0.7% of 50 rolls, 0.8% of
99, 0.7% of 128 flips and 0.7% of 256. It caught every simulated sequence
without repeated neighbours, every one with face counts 9, 9, 8, 8, 8, 8, and
98% of coin flips never run longer than two.

Then an offline warning, the words to write down on one scrolling list ("Written down" works once
it has been scrolled to its end), and the fingerprint to write on the backup ("Seed ready" only shows with it); leaving it wipes the seed.
The new seed isn't loaded: scan or type what you wrote to load it, which also checks the backup.

### Shamir shares

New seed -> Shamir shares splits a new seed into shares
([SLIP-39](https://github.com/satoshilabs/slips/blob/master/slip-0039.md), the
format of Trezor's Shamir backups) instead of showing its words: any *t* of
*n* shares restore it, fewer tell nothing about it. Two steppers pick *t*
(Needed, at least 2) and *n* (Shares, up to 16); it starts at 2 of 3. Then
dice or coins as above (the same made-up check), "Keep them apart", each
share's 20 words on its own screen ("Next share" once scrolled to its end), and
Shares ready with the fingerprint to write on each share. The seed is never
shown, as words or as a QR, and isn't loaded.

- The master secret is made from the rolls or flips exactly as a 12-word seed
  (SHA256, first 16 bytes) and is the BIP-32 seed itself: SLIP-39 has no
  BIP-39 step, so the same rolls give another wallet than as words.
- Sharing needs random numbers (the set's identifier, the polynomial's
  coefficients) and the device has no RNG: they come from HMAC-SHA256 of the
  same rolls under their own label and the split's shape (`seed_shamir_split_key`).
  So the same rolls and split always give the same shares, and another split
  gives unrelated ones. With fewer than *t* shares the secret stays as hard
  to guess as the rolls (128 bits for 50 rolls), not information-theoretically
  hidden as with independent randomness.
- One group (group threshold 1 of 1), extendable flag set, iteration exponent 1
  (20,000 PBKDF2-HMAC-SHA256 rounds), no SLIP-39 passphrase on the shares
  themselves: a passphrase is applied afterwards like any other (Passphrase in
  Wallet options), as SLIP-39's own passphrase.

Scan reads shares written by hand, as it reads a written seed (Scan seed,
below): the same picture, Words found, Check words and fixing a word. Each
word's picture is read against both word lists from one pass of the network
(it spells letters, so it reads SLIP-39's words as well as BIP-39's); the page
is a share's if more of its words were read for sure as a share's. About half
of SLIP-39's words aren't BIP-39 words; one on both lists reads the same
either way. A share's page then gives 20 words (33 if more than 26 were
found), its checksum gates "Matches my backup", and no last word is offered to
fit the checksum. "Matches my backup" adds the share like a typed one; Share
added offers "Scan next share" (reading only SLIP-39's words; a SeedQR there
is refused) or "Type next share". Shares in come out of their own store (up to
8 a set): the page reader needs its buffers between shares.

Enter words -> "Shamir share" takes shares one after another (20 words; "33
words" on the first word for a 256-bit secret). Every word is offered, not
narrowed to the checksum: a share's checksum is three whole words, and
narrowing would hide a typo. A share that fails it keeps its words with a note
to go back and fix one. "Share added" says how many are in and how many to
go; a share entered twice or from another backup is refused there. Once
enough are in (any valid set, groups included), they're combined and the
wallet loads. Shares that don't combine (the digest doesn't match) can only
start over: which one is wrong can't be told. A Shamir seed has no
Back up as QR (the shares are its backup); Passphrase, Child seed and the rest
work as usual.

Back up as QR (Wallet options) copies whatever seed is loaded onto a paper
QR card: a Compact SeedQR (21×21 for 12 words, 25×25 for 24)
shown whole, then copied one part (5×5 squares) at a time, labelled with column letters
and row numbers like the card's grid (21×21 splits 5+5+5+6, so no thin
edge parts). Each part shows one ring of its neighbours greyed, to line up
with what is already on the card; squares a card template pre-prints (the finder
squares, the timing lines, the fixed dark module, and the alignment square on
25×25) are hatched. The blank 12-word cards in [`cards/`](../cards) come with
them printed. Scanning the finished card checks it.

Child seed derives a [BIP-85](https://github.com/bitcoin/bips/blob/master/bip-0085.mediawiki)
child of the loaded seed (BIP39, English, 12 words, child number 0 to
2147483647) and hands it out like a new seed: warning, words, then its fingerprint. The same seed and number always give the same
child; leaving the flow wipes it.

Amounts follow [BIP177](https://github.com/bitcoin/bips/blob/master/bip-0177.mediawiki)
and [bitcoin.design](https://bitcoin.design/guide/designing-products/units-and-symbols/):
whole bitcoins with the ₿ symbol (`₿150,000,000`), with the legacy BTC value
(`1.5 BTC`) under each headline amount for checking against wallets that still
show BTC. A long amount shrinks, then moves under its label; it's never
truncated or drawn over other text.

Review follows SeedSigner's rules: every input must belong to the loaded seed,
change counts as change only if the seed re-derives that exact output script,
and an output that claims our fingerprint but doesn't verify blocks signing.
"Belongs" means the seed re-derives the input's script at every path the PSBT
gives for our fingerprint (BIP84 paths for single-sig); a multisig input's
witness script must also be the descriptor's. A transaction without outputs,
an input that is already finalized, a full previous transaction that isn't the
one spent or disagrees with the witness UTXO, and a redeem script (or a witness
script on a single-sig input) are refused as invalid. More than 16 outputs are
refused too, since review couldn't show them all, and so is a sighash other
than ALL, which would leave outputs or inputs out of the signature. When no key path of an input
is ours, the screen tells two causes apart: another seed's ("for a different
wallet"), or our key with fingerprint `00000000` (its path derives our key) or
no fingerprint or key path at all, which is what wallet apps write when they
hold the key as a bare xpub without its origin; that one asks to add the key again from Connect wallet, which gives
`[fingerprint/path]`. Either way nothing is signed. After signing, every
signature of ours is checked against the reviewed amounts and our own scripts,
and nothing is shown if one doesn't match.
High fees are flagged, as
[bitcoin.design](https://bitcoin.design/guide/daily-spending-wallet/sending/)
asks, by share of the amount sent and by rate (the thresholds are ours).
10% of the amount or 50 ₿/vB shows the fee in amber with a note on Confirm;
50% or 500 ₿/vB turns the fee, total, card and slider red. Neither blocks
signing, since sweeping dust can legitimately cost that much.
Native segwit only, single-sig or multisig, mainnet or testnet (from the PSBT's
derivation paths, or the multisig descriptor's keys). BBQr input isn't supported yet.

Multisig is `wsh(sortedmulti(...))`, up to 15 keys, with the loaded seed as one
cosigner. The device needs the wallet's output descriptor, because a PSBT alone
can name any cosigner keys next to ours:

- Connect wallet, set to Multisig, shows the key to add to the wallet in the
  wallet app. The device only needs the finished wallet's descriptor
- Show the descriptor QR to Scan QR: as
  plain text, as a `crypto-output` UR (BCR-2020-010, sortedmulti with HD keys),
  or as text in a `bytes` UR. `/<0;1>/*`, `/{0,1}/*` and `/0/*` are all read as
  receive 0, change 1, and so is a `crypto-output` key with no children, the way
  Sparrow shows it (pick UR, not BBQr). A checksum, if there is one, must be right
- The seed must really be one of the keys: the key at the origin path the
  descriptor gives for our fingerprint has to be the xpub written there
- A screen then shows M of N, every key's fingerprint and the first receive
  address to check against the wallet app. Only "Use wallet" makes the device
  use it; leaving the screen drops it
- From then on the Sign scanner takes that wallet's transactions (inputs and
  change must be scripts the descriptor derives, not the PSBT's own witness
  scripts) and the Verify scanner its addresses. A multisig transaction
  without a confirmed descriptor is refused
- The device adds its one signature; other cosigners' signatures stay in the
  PSBT. It doesn't combine or finalize: the wallet app does
- The descriptor is kept in RAM only and belongs to the key it was checked
  with: it isn't used with another seed or another passphrase, and wiping the
  seed or unplugging drops it, so it is scanned again next time
- A descriptor whose keys lack `[fingerprint/path]`, or whose fingerprints
  are `00000000` where ours should be, says "Key fingerprint missing": the
  wallet app has to add the keys again with their origin

Not supported: `multi` (unsorted), `sh(wsh(...))` and `sh(...)` multisig,
taproot, miniscript, keys without an origin, Specter's and Coldcard's wallet
file formats.

## Stack

- PlatformIO with the Arduino core for RP2350 (earlephilhower/arduino-pico)
- LVGL 9.2 for the UI
- libwally-core for BIP39/BIP32/PSBT, pinned by commit in `platformio.ini` and
  built without Elements from its single-file amalgamation (`lib/wally`)
- quirc for QR decoding (vendored in `lib/quirc`)
- Inter, Rethink Sans and JetBrains Mono, converted for LVGL (`src/app/fonts`, SIL OFL)

## Build

```bash
pio run
```

The firmware ends up at `.pio/build/rp2350_touch_lcd_2/firmware.uf2`.

The build is reproducible: the same commit gives a byte-identical
`firmware.uf2`, whatever the checkout path or home directory. The platform,
Arduino core, toolchain, LVGL and libwally are all pinned in `platformio.ini`,
and `-ffile-prefix-map` keeps the PlatformIO packages path out of the binary.
The toolchain archives come from URLs in the pinned platform, and PlatformIO
checks no hash for those; the release workflow checks them against
[`toolchain.sha256`](toolchain.sha256) before building.
Each release tag (`v0.1.0`) gets a GitHub release, built by
`.github/workflows/release.yml` on a clean runner: `firmware.uf2`, its
`SHA256SUMS`, and a build provenance attestation that ties the file to that
workflow and tag. Check a downloaded file either way:

```bash
gh attestation verify firmware.uf2 --repo reneaaron/goldfish \
  --signer-workflow reneaaron/goldfish/.github/workflows/release.yml --source-ref refs/tags/v0.1.0
```

Without `--signer-workflow` and `--source-ref` any workflow run in the repo,
on any branch, would pass.

```bash
git checkout v0.1.0 && pio run && sha256sum .pio/build/rp2350_touch_lcd_2/firmware.uf2
```

Build on a clean tree: a dirty tree adds `+` to the version and so changes the
file. Compare against the release's `SHA256SUMS`, not only the hash the web
flasher shows: that page and its file come from the same place. CI prints the
hash of each commit's build in the run summary.

## Tests

```bash
pio test -e test
```

- SeedQR decoding: the vectors in SeedSigner's SeedQR spec
- QR scanning: the pictures in `sim/samples`, in a frame the size of the board camera's (240x180)
- Key derivation: the BIP84 test vector (fingerprint `73c5da0a`, zpub, testnet vpub),
  the same seed's BIP-48 multisig keys (Zpub, testnet Vpub) worked out by embit,
  and the BIP39 vector with passphrase `TREZOR` (root key, fingerprint `b4e3f5ed`),
  removed again and wiped with the seed; with the passphrase, the zpub and vpub
  worked out by embit; a 24-word seed (`abandon` x23 `art`): fingerprint and
  zpub by embit
- BIP39: every 12- and 24-word vector in Trezor's `vectors.json` (16): the
  entropy shows the vector's words, typing the words gives the entropy back,
  and with passphrase `TREZOR` it loads the vector's root key
- UR: SeedSigner's 29-part `crypto-psbt` vector, plus an encode/decode round trip
  and a decode from the encoder's fountain parts alone or with every other fragment missing,
  parts whose header would overrun the decoder's buffer (sequence 0,
  more fragments than the message needs), and a part of a message past 16 KB
  reported as too big
- Multisig descriptor: SeedSigner's native segwit 2-of-3 test wallet, with
  addresses and a witness script worked out by embit; the three spellings of
  the chains, a `crypto-output` UR made with urtypes (also cut short at every
  byte) and one shown by Sparrow 2.5.2 (keys without children), bad checksum, unsupported forms, keys without origin or with fingerprint
  `00000000`, a seed that isn't a cosigner, our
  fingerprint on someone else's key, and a changed passphrase
- Multisig PSBT: that wallet's test input with change, a self-transfer and a
  payment; our signature checked against the transaction and against the hash
  embit signed; a cosigner's signature kept; no descriptor, a 3-of-3 of the
  same keys, and change that pays another script
- PSBT review: SeedSigner's single-sig testnet vector (₿25,000 in, ₿24,857 out,
  ₿143 fee), signing, wrong seed and garbage input; inputs with fingerprint
  `00000000` or no key path told apart from another seed's (single-sig and
  multisig); more than 16 outputs; inputs refused for an input
  script that isn't our key's, a second unverified key path with our
  fingerprint, no outputs, a finalized input, a mismatched previous
  transaction, extra redeem or witness scripts, and a multisig witness script
  that isn't the descriptor's; and a bogus signature of ours already in the
  PSBT, which signing refuses to hand out
- Nonces: the same seed and PSBT give the same signature byte for byte
  (single-sig and multisig, also after wiping and loading the seed again; the
  multisig one is the signature embit gives), and a change of one unit of
  amount, the locktime, a sequence number or one bit of an address gives
  another nonce
- Verify address: BIP84's three addresses (receive 0 and 1, change 0), URIs and their
  amounts, testnet, foreign addresses, and a different seed loaded afterwards;
  multisig receive and change addresses, with and without the descriptor
- Amounts: BIP177 and legacy BTC formatting from ₿0 to the 21M cap
- Made-up rolls: fair dice and coin sequences (rolled once, pasted in) pass;
  counting 123456…, no face twice in a row, too-even face counts, one face
  over and over, alternating and repeating coin patterns are flagged
- BIP-85: the spec's 12 and 24-word BIP39 vectors, child number bounds, and
  the child's fingerprint matching the same seed loaded
- SLIP-39: all 45 of the spec's vectors (valid sets, groups, 256 bits,
  extendable, and every kind of invalid share or set) to the master secret
  and xprv with passphrase TREZOR; shares decoded and encoded back word for
  word; our splits (2 of 3 up to 7 of 16, 128 and 256 bits) restored from
  every subset of the needed size and not from one fewer; the same key gives
  the same shares; a wrong word caught by the checksum; a Shamir seed in the
  wallet with and without a passphrase
- Word reader: the integer network bit for bit against `handwriting/export_words.py`,
  log-probabilities and words read for synthetic strips, a ruled-out word never
  picked, a blank strip read as no word; both lists read from one pass, the
  same BIP-39 word as alone, SLIP-39's list giving its own indexes
- Page reader: a synthetic photo (`sim/samples/handwritten_page.png`, made by
  `handwriting/make_page.py`) of 24 numbered words in two offset columns on ruled
  paper, tilted: every word offered is right and in reading order, at least 20
  offered; the same page at board size (found on a 200-pixel-wide picture, cut
  from 100-row bands of one twice as large) still gives at least 20, where the
  small picture's own strips give about half; with the sharp picture moved 8
  pixels right and 6 up, the shift is found for every word and the reading
  recovers (uncorrected, about a third is read); on pages 130 to 200 pixels
  wide, each box widened to the ink in the sharp picture (only along its row,
  never overlapping the next piece) reads at least 5 more words in all, none
  wrong; at 30% brightness (a dim
  room) every word is still found and as many read; with the writing a third
  as dark and a camera's grain (pale ink) every word is still found and at
  least 18 read; a real board still of 12 pale pencil words, blurry and
  grainy (`sim/samples/board_grainy_card.png`), gives at most 14 boxes and at
  least 10 words read in their slot; the page turned 3 degrees
  over a dark table in the board's 240x180 view, its top edge in view and the
  frame's top darker still, gives no box on the table and at least 19 read; the
  demo word card cut off just under its last row still has both of that row's
  words; the page 400 pixels wide with marker-thick black strokes loses no word
  to the table checks (20 found); a blank page has no words

## Fuzzing

`fuzz/` fuzzes everything a scanned QR reaches (quirc, UR, SeedQR, addresses,
PSBT review and signing) with AddressSanitizer and UBSan, and `oracle/`
checks PSBT review and signatures against embit on random honest and attack
PSBTs. How to build and run them: [`fuzz/README.md`](fuzz/README.md).

## End-to-end tests

```bash
uv run --with-requirements e2e/requirements.txt pytest e2e
```

`e2e/` plays both the user and the wallet app against the simulator, with only
what they have: it reads the screen, touches it (buttons, keyboards, the sign
slider), holds QR pictures up to the camera and scans the QR codes the signer
shows. The wallet app is a small stand-in for Sparrow built on embit
(`e2e/hostwallet.py`), not Sparrow itself: it never sees the seed, makes
descriptors and PSBTs from the key it scans off Connect wallet, shows them as
single or animated UR QR codes, and checks every signature that comes back
before finalizing the transaction. Coins are made up; nothing is broadcast.

- Single-sig: a new seed from dice rolls, its words typed back in, the wallet
  linked from the xpub QR, a receive address verified, a transaction with
  change reviewed and signed; a 24-word seed typed in; SeedQR Standard and Compact; the QR card check;
  an animated PSBT joined mid-cycle (fountain parts only) both ways and a base64 frame; the signed QR read in full screen;
  another seed's transaction, another wallet's address, and fake change;
  a transaction whose key has fingerprint `00000000` or no key path; 9 outputs;
  SIGHASH_NONE;
  a passphrase typed on the keyboard giving the key and signatures embit
  derives from the same words and passphrase, and removed again; the largest
  transactions the heap signs (60 inputs; 16 outputs), and 70 inputs refused as too big while signing
- Multisig: Connect wallet's four keys (single-sig and multisig, mainnet and
  testnet) against embit; a 2-of-3 around the linked multisig key, refused until its descriptor is
  scanned and confirmed, then signed and finalized with a cosigner; every
  spelling of the descriptor at both scanners; a 3-of-5 after a cosigner has
  signed; wallets the seed isn't in, a forged fingerprint, `multi`, keys
  without origin or with fingerprint `00000000`, a wrong
  checksum; change to another multisig; the descriptor gone after a wipe;
  a 15-input transaction through a camera that reads each frame twice and
  misses three in four; a 35-input one, past 16 KB, refused as too big with
  what to do
- Brightness: the panel opens from a drag at the top edge (also one that
  starts on the back button, which isn't pressed), not from one further down,
  and closes from a tap below it (which doesn't reach the screen under it) or
  a drag back up
- Written shares: SLIP-39's 2-of-3 vector written by hand on two pages, read
  on Home's Scan as a share (not a seed), the unread words fixed on Check
  words (best guess or SLIP-39's keyboard), the second page from "Scan next
  share", loading the reference code's wallet; a SeedQR refused on Scan share
  and Back to the shares so far; the demo seed's page still a seed
- Shamir shares: 2 of 3 and 3 of 5 made from dice, every share combined in
  Trezor's reference code (`shamir-mnemonic`) to the rolls' secret and the
  fingerprint on Shares ready; shares typed back in loading that wallet with
  no Back up as QR; SLIP-39's own 2-of-3 vector typed in; a wrong word, the
  same share twice and a share of another backup refused
- Made-up rolls: counted dice and patterned coins warned only after the last
  one; Start over clears them, "I really rolled these" gives SeedSigner's
  words for them; fair rolls go straight on
- Written words: a handwritten page held still on Scan seed is read without a
  tap, and Retake waits for the view to change; a QR held still isn't

The simulator runs headless for this (`SIM_CONTROL=1`, commands on stdin, see
`src/sim/main.cpp`), on a clock that only moves when the test says so. A
failing test prints the signer's screen and saves it as `e2e/failure_*.png`.

A simulator that stops answering doesn't stall the tests or stay behind: it
gives up on itself after 30 real seconds on one command (`SIM_WATCHDOG`), saying
which command and LVGL's last warning; a command with no answer in 60 seconds
fails and kills it; and closing kills one that doesn't exit. LVGL's warnings go
to stderr in the simulator. These guard the tests, not the firmware.

For the board's camera, `e2e/qr_player.py --out <file>.html` writes a page that
plays what Sparrow would: the test SeedQR, then testnet PSBTs for that seed in
three sizes as animated UR at Sparrow's three densities, at its 200ms a frame.
Hold the board up to the screen and long-press the preview for the scan speed.

## Desktop simulator

`src/app` also builds for Linux, in a 240×320 X11 window where the mouse acts
as the touch screen (a white dot shows the pointer). Needs `libx11-dev`.

```bash
pio run -e sim && .pio/build/sim/program
```

Camera: the simulator "sees" the image at `sim/camera.png` (or
`$SIM_CAMERA`), reloaded when the file changes, fitted into the board's
240x180 view. With the scan screen open:

```bash
cp sim/samples/handwritten_page_demo.png sim/camera.png
```

`sim/samples` holds handwritten test backups (`handwritten_page_demo.png`, a
word card from [`cards/`](../cards) with the 12 words of the height demise test seed;
`handwritten_page.png`, a page of 24 words),
SeedSigner's public test SeedQRs, a photo of a stamped plate, and `testseed_height_demise_*` / `testpsbt_height_demise_base64.png`, a
matching seed and testnet PSBT from SeedSigner's tests for trying the signing
flow. `mainpsbt_height_demise_base64.png` is the same transaction on mainnet
(made up by `sim/make_mainnet_psbt.py`); the screenshots use it.

Screenshots of the whole flow, no window:

```bash
SIM_SHOTS=docs/screens .pio/build/sim/program
```

Memory: the simulator gives the app the board's heap, `APP_HEAP_BYTES` in
`include/heap_budget.h` (`src/sim/heap.cpp`, linked over malloc), so a step
that doesn't fit says "Out of memory" there too, and the e2e tests catch it.
The board build fails when its static data leaves less heap than that
(`heap_check.py`). The browser simulator shares the camera sizes
(`src/sim/fit.h`) but not the heap limit.

The simulator doesn't model the rest of the hardware: SPI timing, the PIO
camera and secure boot only show up on the real board.

## Browser simulator

The same `src/app`, compiled to WebAssembly with Emscripten, with `src/web`
in place of `src/sim`: the screen is a `<canvas>`, the pointer is the touch
screen, and the camera sees a picture the page hands it (one of a few
`sim/samples`: a filled-in word card of the test seed, `handwritten_page_demo.png`, which the
firmware reads 12 of 12, and a transaction for it). It runs on the website's hero device
after "Plug it in" ([`web/sim.js`](web/sim.js)); Unplug stops it and zeroes its
memory. Needs `emcc` (emsdk 4.0.10).

```bash
pio pkg install -e sim          # once: LVGL and libwally
make -C web -j                  # -> .pio/build/web
mkdir -p /tmp/site && cp -rL ../landing/. /tmp/site && cp -r .pio/build/web /tmp/site/sim
python3 -m http.server -d /tmp/site    # then "Plug it in" on the landing page
```

The `Website` workflow (`pages.yml`) builds it from `main` and publishes it at `/sim/`.
It's a demo: a browser tab isn't stateless, and the page says not to use a real
seed there.

## Layout

- `src/app`: UI, SeedQR, wallet and QR scanning, shared by both targets
- `src/board`: display (SPI), touch (I2C), camera (OV5640, PIO) and `setup()`/`loop()`
- `src/sim`: X11 window, mouse input and the image-file camera
- `src/web`: canvas, pointer and page-fed camera for the browser simulator (`web/Makefile`)
- `test`: unit tests (native)

## Flash

1. Start the bootloader. A board already running this firmware: on Home, tap
   the version in the top right corner, then Restart (`UI_UPDATE`; Home only
   shows with no seed loaded). The first time, or when the firmware doesn't
   start: take the board out of the case, hold BOOT (bottom edge, right of
   USB-C seen from the back) and plug in USB-C. Either way a drive called
   `RP2350` appears.
2. Copy `firmware.uf2` onto it. The board reboots into the firmware.

[`flasher/index.html`](../flasher/index.html) does step 2 from Chrome or Edge
on a computer: it asks for the `RP2350` drive, refuses any other folder, and
writes the file there. The `Website` workflow publishes that page on GitHub
Pages together with the latest release's `firmware.uf2`, after checking it
against the release's `SHA256SUMS` and attestation, and the page shows the
file's version, commit and SHA-256. The page is untested on a
real board (copying the file onto the drive by hand works).

Dove, the companion app, does step 2 too (Settings → Update Goldfish): it
downloads the latest release's `firmware.uf2`, checks it against the
release's `SHA256SUMS` (not the attestation), waits for the `RP2350` drive
and copies the file there; tested on a board (`companion/README.md`).

Updating is the same steps with a newer file. Nothing is stored on the board,
so there is nothing to migrate and an older version can be flashed back. The
home screen shows the running version in the top right corner: the tag for a
build of a tagged commit, otherwise the short commit hash, with a `+` when the
build had uncommitted changes (`version.py`). The bootloader takes any UF2:
there is no signature check.

The firmware is built without a USB stack, so the running device doesn't show
up on a computer: there is no serial log and `pio run -t upload` can't reset
it. Flashing always goes through the chip's built-in bootloader, started by
BOOT or by Restart on the Update firmware screen. That bootloader is in ROM and stays reachable over USB whatever
the firmware does, so power the device from a charger or power bank, not a
computer, when a seed is loaded.

## What to check on first boot

- The home screen appears with the right colours (if colours look inverted
  or red/blue swapped, adjust `0x21`/`0x36` in `src/board/display.cpp`).
- Buttons react where you touch. If touches are mirrored or swapped, fix the
  mapping in `src/board/touch.cpp` (marked TODO).
- The scan screen shows the camera image. If it stays black, the line under
  it says why: `Chip id 0x…, not 0x5640` (camera not found or not an OV5640)
  or `No image within 1s` (no pixel clock or sync). If the image is
  blurry on an autofocus module, tune `CAM_FOCUS` in `src/board/camera.cpp`.

## Pin map

See `include/board_pins.h`. Taken from Waveshare's demo code
(RP2350-Touch-LCD-2.zip on the Waveshare wiki), which also contains the camera
example (`C/02-CAM`, OV5640 over PIO) the camera driver is ported from.

## Next steps

- Camera: test on hardware, tune focus and orientation
- Test against Sparrow end to end (testnet)
- BBQr input
- Secure boot with picotool
