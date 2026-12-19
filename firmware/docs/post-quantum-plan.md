# Post-quantum signing: findings and open work

Goal: Goldfish and Dove as the first wallet with post-quantum signatures built
in. Nothing here is shipped; this file keeps what was measured and what is left.

Copy rule until mainnet activation: say "SHRINCS support (signet)", never
"quantum-safe" or "quantum-proof".

## Timeline (as of 2026-12-05)

- Nine core developers made post-quantum their top priority; target **Jan 31,
  2027** for at least a final SHRINCS spec (Presidio Bitcoin Jam, "Bitcoin's
  Post-Quantum Future", ~Dec 4).
- **Jan 26–27, 2027:** Bitcoin Optech event for product builders, Nashville.
- Activation: optimistic **May 2027**, moderate **Aug 2027** (the hosts' own
  estimate, not the developers').

## Findings

- **Scheme:** SHRINCS (shrincs-bip, WIP). Goldfish keeps nothing in flash, so
  it can only use the **stateless** path: SLH-DSA (FIPS 205) with n=16, h=45,
  d=5, h'=9, a=13, k=10. Signature 5,777 B per input (Schnorr: 64 B).
- **Spec match:** slhdsa-c plus one parameter struct gives the spec's `sl_root`
  for all 6 keygen vectors and a byte-identical stateless signature (shrincs-bip
  `a3bd21d`, checked on the host). Mapping: `sk = sk_seed‖sk_prf‖pk_seed‖sl_root`,
  message `0x00‖len(ctx)‖ctx‖sf_root‖msg`, `opt_rand = pk_seed`, signature
  `0xFF‖SLH-DSA sig`.
- **Board (RP2350, 150 MHz), bare bench:**

  | | Software SHA-256 | SHA-256 accelerator |
  |---|---|---|
  | Sign, 1 input | 35.0 s | **11.3 s** |
  | Keygen (stateless part) | 5.9 s | **1.9 s** |
  | Verify | 31 ms | |

  The accelerator output is byte-identical to software. It can't load a
  midstate, so each hash is 2 blocks.
- **Deployment:** the draft puts SHRINCS in a new Tapscript leaf version 0xC2
  (CHECKSIGMUX) under P2TR or P2MR (BIP-360). Goldfish today signs only segwit v0.
- **Live networks:** no Bitcoin signet runs SHRINCS or 0xC2. Bitcoin Inquisition
  has no PQ code. Liquid runs Blockstream's SHRINCS Simplicity verifier (older
  shrincs-cpp format). LayerTwo Labs' `bip360p_enforcer` enforces P2MR with
  SLH-DSA-SHA2-128s (standard params) beside an unmodified Bitcoin Core.

> **Warning:** unknown leaf versions are anyone-can-spend until activation.
> No mainnet outputs with 0xC2 leaves before the soft fork enforces them.

## Todo

### Firmware: signer core (now, independent of Jan 31)

- [x] `src/app/shrincs` logic module over `lib/slhdsa` (slhdsa-c at dbfe42e,
      SHA2 files only; local changes marked: the SHRINCS parameter sets at the
      end of `slh_sha2.c`, `slh_var.h` sized for n=16, k=10). In the `test` env
      and the web build; no screen uses it yet
- [x] `platform_sha256_blocks` hook: the accelerator in `src/board/main.cpp`,
      used only after a self-check on SHA-256("abc"); a weak software default
      elsewhere
- [x] `test_shrincs` suite with the spec vectors (6 keygen `sl_root`, the
      stateless signature byte for byte, tampering, context, oversized input)
- [x] Every signature is verified in software before it's handed out (a fault
      in the accelerator can't leak a broken signature)
- [x] On the board, through the accelerator: all spec vectors match (8/8);
      `sl_root` 2.2 s, sign 13.2 s including the check, verify 35 ms
- [x] Stack: as vendored, signing needed ~4.4 KB and verifying ~4.8 KB, more than
      core 0's 4 KB stack (core 1's stack is right below it). Now measured on
      the board: sign 2.1 KB, verify 1.9 KB, `sl_root` 1.3 KB
- [ ] Where signing runs: 2.1 KB inside an LVGL callback leaves little of
      core 0's 4 KB. Run it on core 1 as a job (its stack is shallow, and the UI
      stays live for a progress screen), or from the main loop, not from an
      event callback. Measure the margin in the real UI
- [ ] `sf_root`: WOTS+C keygen (SHRINCS/libshrincs, MIT, formally verified);
      measure the depth-0 stateful tree that only ever signs stateless
- [ ] Hook overhead: 13.2 s against 11.3 s in the bare bench (per-call cost
      around the accelerator); then the second core in software beside it, DMA,
      a higher clock
- [ ] Progress screen for a ~13 s signature per input (one plain sentence)

### Firmware and Dove: Taproot (the long pole)

- [ ] BIP341/342 sighash, script-path signing
- [ ] BIP371 PSBT fields; `tr()` descriptors
- [ ] Security invariants for Taproot: change re-derivation, leaf and control
      block checks, account checks (`psbt_review`)
- [ ] Dove: build and watch Taproot script-path outputs; e2e against the sim
- [ ] Decide output form: P2TR with NUMS internal key (key path stays
      quantum-vulnerable otherwise) or P2MR, per what the spec settles on

### Transport: QR

- [ ] Return only signatures to Dove instead of the whole signed PSBT
- [ ] The signed PSBT shares the UR decoder's buffer (`signed_buf` is
      `ur_dec.message`, 16.6 KB): about 2 inputs at ~6 KB each. Either return
      signatures one input at a time (no big buffer), or spend ~16 KB more of
      the ~92 KB app heap. Same limit for `UR_MAX_MESSAGE` on the way in
- [ ] Denser or faster animated frames; test with the webcam on the 240×320 screen
- [ ] Dove: fee estimates for ~1,444 vB per input (about 20× today); coin
      selection that prefers fewer inputs

### Keys and watch-only

- [ ] Seed → SHRINCS key derivation and tree structure (no standard yet; a
      seed restored elsewhere must give the same public key)
- [ ] No xpub: export per-address public keys (48 B each) from Goldfish to Dove,
      in batches; ~2 s per key on the board with the accelerator
- [ ] Re-derive keys after every boot (nothing in flash); measure for 20 addresses

### Spec tracking

- [ ] CI job: regenerate shrincs-bip vectors at a pinned commit, check the
      fingerprints, run them against our C
- [ ] Follow open spec issues: shrincs-bip #122 (0xC2 signed digest), #83/#123 (Schnorr flag)
- [ ] Re-check everything against the frozen spec after Jan 31

### Test networks

- [ ] Check whether Blockstream's Simplicity verifier accepts the spec's
      stateless vector (decides whether Liquid testnet is a target)
- [ ] If yes: a board-signed SHRINCS spend verified on Liquid testnet
- [ ] Private signet with `bip360p_enforcer` (SLH-DSA-128s) to build the
      P2MR / tapscript / PSBT flow end to end
- [ ] When a SHRINCS signet appears: receive, sign on the board, broadcast from Dove

### Optech event, Jan 26–27

- [ ] Register
- [ ] Bring the board demo (11 s stateless signature over QR)
- [ ] Questions: seed derivation standard and structure for stateless-only
      signers; PSBT fields for 0xC2 and SHRINCS; watch-only key export; P2TR
      with NUMS or P2MR

### Copy

- [ ] Landing, Dove page and READMEs: nothing post-quantum until it runs on
      signet; then "SHRINCS support (signet)"; "quantum-safe" only after
      mainnet activation
- [ ] `SECURITY.md`: add the post-quantum claims only when they're true

## Sources

- [PBJ: Bitcoin's Post-Quantum Future](https://podcasts.apple.com/us/podcast/bitcoins-post-quantum-future/id1804198027?i=1000805779059)
- [SHRINCS/shrincs-bip](https://github.com/SHRINCS/shrincs-bip) (SHRINCS.md, leaf-version-0xC2.mediawiki)
- [SHRINCS/libshrincs](https://github.com/SHRINCS/libshrincs)
- [kdmukAI-bot/post-quantum-signature-benchmarks](https://github.com/kdmukAI-bot/post-quantum-signature-benchmarks): SHRINCS stateless and other schemes timed on this same board
- [pq-code-package/slhdsa-c](https://github.com/pq-code-package/slhdsa-c)
- [Blockstream: hardware wallets and post-quantum signatures](https://blog.blockstream.com/hardware-wallets-post-quantum-signatures/)
- [BlockstreamResearch/shrincs-simplicity-verifier](https://github.com/BlockstreamResearch/shrincs-simplicity-verifier)
- [LayerTwo-Labs/bip360p_enforcer](https://github.com/LayerTwo-Labs/bip360p_enforcer)
