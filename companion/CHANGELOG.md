# Dove changelog

What changed in each Dove release. A release's section here becomes the top
of its GitHub release. `.github/workflows/companion-release.yml` refuses a
`dove-v*` tag without a `## <version>` section (`## 0.3.0` for `dove-v0.3.0`).

Each section opens with one sentence on what the release brings. Only when a
release fixes something that could cost coins or show which addresses are
yours, it opens with **Please update soon.** and says why.

Written once per release, not per PR: draft the section from
`git log <last tag>..HEAD -- companion/` and the site changelog
(`changelog/index.html`), keep only what a user would notice, and merge it in a
small release PR before pushing the tag.

## 0.2.0 · 1 December 2026

The first release.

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
