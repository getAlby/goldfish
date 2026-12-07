# Dove changelog

What changed in each Dove release, and how soon to update. A release's section
here becomes the top of its GitHub release. `.github/workflows/companion-release.yml`
refuses a `dove-v*` tag that has no `## <version>` section (`## 0.3.0` for
`dove-v0.3.0`) or no **Update:** line in it.

**Update:** says how soon to install it:

- **now**: fixes a problem that could cost you coins or give away which
  addresses are yours.
- **recommended**: fixes worth having soon.
- **when you like**: new features and polish; your current version is fine.

Write changes as you merge them under `## Unreleased`; at release, rename it to
the version and date and start a new empty `## Unreleased`.

## Unreleased

- **Finding your payments** is private by default: Dove asks Bitcoin's own
  network over its built-in Tor, so no server learns your addresses. The first
  sync shows its progress and the time left.
- **Multisig backup sheet**: a signer's row says Note instead of Held by.

## 0.2.0 · 1 December 2026

**Update: when you like.** The first release.

- A watch-only wallet for Goldfish, single-sig or multisig, with a first-use
  wizard. Linux only, not for real funds yet.
- **Multisig setup** has a backup step: print a sheet with every signer's key,
  the descriptor as QR codes Goldfish can read, and how to get your coins back,
  or save the descriptor as a file.
- **Sending**: transactions go out as QR codes and come back through your
  webcam, or by file or text for a cosigner with no camera, then out to Bitcoin
  peers over built-in Tor.
- **Your payments stay apart**: a fresh address for every payer, and a warning
  when you pay an address used before.
- **Update Goldfish** straight from Dove, checked against the release.
- Optional password to lock Dove's saved settings.
