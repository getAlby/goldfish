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
- **Same board, measured independently:** kdmukai's
  [post-quantum-signature-benchmarks](https://github.com/kdmukAI-bot/post-quantum-signature-benchmarks)
  (`6e4b4b9`, 2026-12-15; made by an AI agent for SeedSigner-class boards, not
  independently reviewed) times SPHINCS+ 2^40, the same parameters as the
  draft's stateless path, on the Waveshare RP2350-Touch-LCD-2 at 150 MHz.
  Every faster build signs byte-identically to the plain one:

  | Build | Sign | What it adds | RAM it costs |
  |---|---|---|---|
  | Portable C | 37.1 s | | |
  | SDK accelerator driver | 10.3 s | ≈ our hook (11.3 s bare, 13.2 s in the module) | |
  | Registers directly, hot code in SRAM, -O3 | 7.71 s | | ~39 KB SRAM for code |
  | Optimized, one core | 2.93 s | keeps the 512 top-tree leaves (17% fewer hashes); drives the accelerator from the signing loops (~311 cycles per hash, floor ~290) | + 8 KB per key |
  | Optimized, two cores | 2.61 s | core 1 hashes ~15% of the leaves in software | + ~22.5 KB static |

  Their other findings that matter here: two cores both going through the
  one accelerator are slower than one (it's shared); their stateless signing
  peaks at 4,224 B of stack and 5,792 B of heap (ours: 2.1 KB stack after
  sizing `slh_var.h`); keygen 1.06–1.24 s at level 3; verify 7.2 ms. For
  comparison they cite COLDCARD at 4.55 s and portable-C builds on Jade Plus
  (43.3 s) and Trezor Safe (53.5 s). The fast builds aren't reviewed for side
  channels (their footnote lists known variable-time points), and the SRAM
  figures are for code that our ~92 KB app heap and static data would have
  to fit around.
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
- [ ] Speed, in the order the RP2350 benchmark above shows pays off (each
      step checked byte for byte against the spec vectors, and kept only if
      the RAM fits):
      1. Hook overhead: 13.2 s against 11.3 s bare and 10.3 s through the SDK
         driver; register-level access, the hash loop in SRAM (their level 3:
         7.71 s). Move only the hot loop, not the 39 KB they did
      2. Drive the accelerator from inside the signing loops instead of one
         call per hash (their `harness/pico/sha256_rphw.h`,
         `docs/knowledge/rp2350-sha256-accelerator-*.md`)
      3. Keep the 512 top-tree leaves for the loaded key (8 KB, public values,
         RAM only, gone on wipe): 17% fewer hashes
      4. Core 1 hashing some leaves in software beside the accelerator only
         if it's worth ~22.5 KB; never both cores on the accelerator
      Target ~3 s per input (their 2.93 s on one core). A higher clock comes after
- [ ] Side channels: read their list of variable-time points before taking
      any of their optimized code
- [ ] Progress screen for a signature per input (one plain sentence); its
      length depends on the speed work above (13 s now, ~3 s possible)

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
- [ ] Bring the board demo (a stateless signature over QR, as fast as the speed work above gets it)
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
- [kdmukAI-bot/post-quantum-signature-benchmarks](https://github.com/kdmukAI-bot/post-quantum-signature-benchmarks) (report: [kdmukai-bot.github.io/post-quantum-signature-benchmarks](https://kdmukai-bot.github.io/post-quantum-signature-benchmarks/))
- [pq-code-package/slhdsa-c](https://github.com/pq-code-package/slhdsa-c)
- [Blockstream: hardware wallets and post-quantum signatures](https://blog.blockstream.com/hardware-wallets-post-quantum-signatures/)
- [BlockstreamResearch/shrincs-simplicity-verifier](https://github.com/BlockstreamResearch/shrincs-simplicity-verifier)
- [LayerTwo-Labs/bip360p_enforcer](https://github.com/LayerTwo-Labs/bip360p_enforcer)
