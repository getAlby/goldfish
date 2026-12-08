# PQSB-segwit vault: implementer's spec (Dove + Goldfish)

Source studied (read only, nothing run): Espresso Systems' PQSB, MIT, commit `4fac166`,
`pqai-btc-everything/implementation-app` (abbreviated `app/` below) and `Paper/introspection-pqsb.tex`
(§5.2 distance predicate, §6 PQSB-segwit, App. C script). Where paper and code differ, the **code is authoritative**:
it is what was spent on mainnet (`app/mainnet/pins-88-1-*.hex`).

Every byte layout below was checked independently against that mainnet spend with a small parser and secp256k1
verifier written for this study (not the reference's code): script, witness order, all 10 BIP143 digests, all
37 signature checks, picks, pins and the arrangement count (120). Section 6 gives the results.

Terms: `q` = `N` = secp256k1 group order. *Position* = gate (the paper's ℓ, 0-based here: 0..8). *Entry* = commitment.
"Level 80" means first length 56 bytes, "level 88" means 55.

## 0. Parameters (the only layout we build)

| | level 80 | level 88 |
|---|---|---|
| commitments N | 79 | 79 |
| positions h | 9 | 9 |
| pinned positions c (= `k` in code) | 4 (positions 0..3) | 4 |
| cutoff μ | 120 = (h−c)! | 120 |
| lengths D_0..D_8 of T (bytes, incl. sighash byte) | 56, 59×8 | 55, 59×8 |
| witness script | 1,985 bytes, 201 counted ops | same |
| forger bound a try | 2^-80.09 | 2^-88.09 |
| signer's expected tries | 2^31.79 ≈ 3.7·10^9 | 2^39.79 ≈ 9.5·10^11 |

`app/qsb2/p2wsh_pins.py: LEVELS = {80: ((56,) + (59,) * 8, 79, 4), 88: ((55,) + (59,) * 8, 79, 4), ...}`.

## 1. Lock generation

### 1.1 Fixed constants (`app/qsb2/predicate.py`)

```
k    = (N + 1) / 2          # = 2^-1 mod N; so 1/k = KINV = 2
R    = k·G                  # "half of G"
r    = X(R) mod N = 0x3b78ce563f89a0ed9414f5aa28ad0d96d6795f9c63   # 21 bytes, top bit clear: no DER pad
```

Assert in both implementations: `r` above, DER length of r = 21. Precompute `r_inv = r^-1 mod N`.

### 1.2 Window bounds for a length D (`predicate.bounds`)

```
b = D - 28                      # bytes of T's second integer, as a DER INTEGER (pad byte included)
a = 2^(8b - 9)                  # smallest u whose minimal DER INTEGER has exactly b bytes
L = 2^(8b - 1) - 1              # largest such u
T has exactly D bytes  <=>  a <= u <= L,  u = min(t, N - t)
```

| D | b | a | L |
|---|---|---|---|
| 55 | 27 | 2^207 | 2^215 − 1 |
| 56 | 28 | 2^215 | 2^223 − 1 |
| 59 | 31 | 2^239 | 2^247 − 1 |

`p_exact(D) = 4(L − a + 1)/N`: 2^-39.006 (55), 2^-31.006 (56), 2^-7.006 (59).

### 1.3 The scalars s_1..s_79 and their constraints

Rules (`p2wsh.Lock.check_setup`, which both our implementations must run as an assertion on every lock):

1. `L59 < s_j <= (N - 1)/2` where `L59 = 2^247 − 1` (L of the **loosest** length, 59). Upper half excluded = low-s.
2. All 79 commitments distinct.
3. Sort the 158 *signed* values `{s_j, N − s_j}`; every circular gap (including the wrap gap `min + N − max`) is
   **> 2·L59**. This guarantees at most one opening can pass any position, and is what makes the sorted lookup exact.
4. Script ≤ 201 counted ops (always true for this layout).

Consequence: since `s_j ≥ 2^247`, the DER INTEGER of s_j is always exactly **32 bytes** (2^247..2^255−1 is either
31 bytes with top bit set + 0x00 pad, or 32 bytes with top bit clear). So every opening Σ_j is exactly 60 bytes.

Reference generation (`p2wsh.Lock.generate`), cell construction:

```python
L = bounds(59)[1]                        # 2^247 - 1
lo, hi = L + 1, (N - 1) // 2 - L         # lo = 2^247
width  = (hi - lo + 1) // n              # n = 79: ~2^248.68
spread = width - 2 * L - 1               # ~2^247.28; must be >= 2^200
cells  = shuffled(range(n))              # secret permutation (SystemRandom)
s[j]   = lo + cells[j] * width + randbelow(spread)     # j = 0..78; s[j] is entry j+1, i.e. C_{j+1}
key    = 1 + randbelow(N - 1)            # ordinary private key, fresh per lock
```

Exact values for n = 79:
```
lo     = 0x80000000000000000000000000000000000000000000000000000000000000            (2^247)
hi     = 0x7f7fffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a1
width  = 0x19b8b577e613716aefcc26e2d5df984da4ba36c6590a9853d29d678ca3aac28
spread = 0x9b8b577e613716aefcc26e2d5df984da4ba36c6590a9853d29d678ca3aac29
```
Adjacent cells keep values ≥ `width − spread + 1 = 2L + 2` apart, and the mirror `N − s_max` stays > 2L from s_max
because s ≤ hi; so rule 3 holds by construction.

**Deterministic derivation on Goldfish (our design, not in the reference):**

* Do **not** draw s_j uniformly in the range and reject on spacing. The signed density is ~62% of the ring
  (158 · 2L / N); a uniform draw of all 79 collides ~50 times on average, so whole-set rejection never terminates,
  and per-scalar sequential rejection approaches the 1-D parking limit (~75%) with a fast-growing rejection rate.
  Use the cell construction above, which needs no rejection for spacing.
* Derive, with domain separation per lock index (secrets must never repeat across locks; `security.md`, "Fresh secrets"):
  * the cell permutation: Fisher–Yates over 79 with each step's choice from a 512-bit PRF output reduced mod (i+1)
    (bias < 2^-500), or rejection on a 7-bit value;
  * `r_j` in `[0, spread)`: 512-bit PRF output mod `spread` (bias ~2^-264), or rejection on a 248-bit value
    (acceptance ≈ spread/2^248 ≈ 61%);
  * the ordinary key: e.g. a BIP32 child (must be in [1, N−1]).
* The secret cell order is what the reference does. It is not obviously load-bearing (each s keeps ≥2^247 values in
  its cell), but keep it so locks are distributed exactly as the reference's.
* Run `check_setup` after derivation anyway.

### 1.4 Byte encodings

Opening (60 bytes, sighash ALL appended, `ecc.der(r, s)`):
```
30 39 02 15 3b78ce563f89a0ed9414f5aa28ad0d96d6795f9c63 02 20 <s_j, 32 bytes big-endian> 01
```
```
C_j   = HASH160(Σ_j) = RIPEMD160(SHA256(Σ_j))      # 20 bytes, over all 60 bytes incl. the 0x01
tag_j = SHA256(Σ_j)                                 # 32 bytes; only pinned entries' tags are ever shown
```
Ordinary public key: 33-byte compressed SEC of `key·G`.

Short signature T at length D (`predicate.items`):
```
30 (D-3) 02 15 <r 21 bytes> 02 (D-28) <u as minimal DER INTEGER, exactly D-28 bytes> 01
```
u = min(t, N−t) so T is low-s. A minimal DER INTEGER of b bytes is either b value bytes with top bit clear, or
`00` + (b−1) bytes with top bit set; the window [a, L] is exactly that set, so no special casing beyond ordinary
minimal DER. Keys A, B: 33-byte compressed SEC.

## 2. Witness script and witness

### 2.1 Script (`p2wsh_pins.script_of`), 1,985 bytes

Commitment order: **C_79 pushed first, C_1 pushed last** (C_1 on top of the stack). Entry index `e` (0-based, as in
the code's `lock.s[e]`) ↔ C_{e+1}; "place 0" of the pool is C_1.

Numbers are minimal pushes (`script.num`): 1..16 → OP_1..OP_16, else `push(encode_num(v))`; all depths here are
17..100 so they are `01 xx`.

```
offset 0      79 × [14 <C_j 20 bytes>]  for j = 79 down to 1                           1,659 bytes
offset 1659   selections and pins (123 bytes)
              pos 0 (pinned):  <79> PICK ROLL <81> PICK HASH160 EQUALVERIFY  <78> ROLL       ROLL <82> ROLL RIPEMD160 EQUALVERIFY
              pos 1 (pinned):  <81> PICK ROLL <83> PICK HASH160 EQUALVERIFY  <80> ROLL 1 ADD ROLL <84> ROLL RIPEMD160 EQUALVERIFY
              pos 2 (pinned):  <83> PICK ROLL <85> PICK HASH160 EQUALVERIFY  <82> ROLL 2 ADD ROLL <86> ROLL RIPEMD160 EQUALVERIFY
              pos 3 (pinned):  <85> PICK ROLL <87> PICK HASH160 EQUALVERIFY  <84> ROLL 3 ADD ROLL <88> ROLL RIPEMD160 EQUALVERIFY
              pos 4:           <87> ROLL ROLL <88>  PICK HASH160 EQUALVERIFY
              pos 5:           <90> ROLL ROLL <91>  PICK HASH160 EQUALVERIFY
              pos 6:           <93> ROLL ROLL <94>  PICK HASH160 EQUALVERIFY
              pos 7:           <96> ROLL ROLL <97>  PICK HASH160 EQUALVERIFY
              pos 8:           <99> ROLL ROLL <100> PICK HASH160 EQUALVERIFY
offset 1782   33 × OP_2DROP                         # 79 − 9 − 4 = 66 commitments left
offset 1815   9 × ECDSA block (15 bytes each), D = D_i:
              OVER 3 PICK CHECKSIGVERIFY  3 PICK SIZE <D> EQUALVERIFY  OVER CHECKSIGVERIFY
              CODESEPARATOR  CHECKSIGVERIFY CHECKSIGVERIFY
offset 1950   21 <ordinary pubkey 33> CHECKSIG
```
General depths (0-based position i, N = 79, c = 4): pinned i < c: index copy `N+2i` (PICK), opening `N+2i+2`,
index `N+2i−1` (ROLL), tag `N+2i+3`; unpinned i ≥ c: index `N+3i−c` (ROLL), opening `N+3i−c+1`.

Hex of offsets 1659..1985 (level 88; level 80 differs only in the first block's `<D>`: `0138` instead of `0137`,
and the pubkey):
```
selections+pins (123 B):
014f797a015179a988014e7a7a01527aa6880151797a015379a98801507a51937a01547aa688
0153797a015579a98801527a52937a01567aa6880155797a015779a98801547a53937a01587aa688
01577a7a015879a988015a7a7a015b79a988015d7a7a015e79a98801607a7a016179a98801637a7a016479a988
drops (33 B):        6d × 33
block D=55 (15 B):   785379ad53798201378878adabadad
block D=59 (15 B):   785379ad537982013b8878adabadad        (× 8)
tail (35 B):         21 <pub33> ac
```
Per block, top of stack is `[B, Σ, A, T]`; the four checks are (sig, key, digest):
`(Σ, A, z1)`, `(T, B, z1)`, then after the separator `(Σ, B, z0)`, `(T, A, z0)`. `SIZE <D> EQUALVERIFY` pins T's
exact length.

scriptPubKey: `00 20 SHA256(script)` (P2WSH).

### 2.2 Witness stack (51 elements), `PinLock.witness`

Serialized order, first element = bottom of stack:
```
[ordinary_sig,
 T_8, A_8, Σ_8, B_8, idx_8,
 T_7, A_7, Σ_7, B_7, idx_7,
 ... (positions 6, 5, 4 the same) ...
 tag_3, T_3, A_3, Σ_3, B_3, idx_3,          # pinned positions carry their pin's tag below the group
 tag_2, T_2, A_2, Σ_2, B_2, idx_2,
 tag_1, T_1, A_1, Σ_1, B_1, idx_1,
 tag_0, T_0, A_0, Σ_0, B_0, idx_0,          # idx_0 is the top of the stack
 witness_script]
```
50 items + script. `idx_i` is a minimal script number (`encode_num`): index 0 is the **empty** item, otherwise one
byte (max 78). Sizes: Σ 60, T D_i, A/B 33, tag 32, idx 0–1, ordinary sig 71–73. All ≤ 80 bytes.

`tag_i` is the tag of the pin entry of position i (not of position i's own entry); see 4.5.

## 3. Digests

### 3.1 The h + 1 = 10 digests

All BIP143 (segwit v0), **SIGHASH_ALL (1)**, input index 0, `amount` = the P2WSH output's value:

```
D_m = SHA256d( version(4 LE) ‖ hashPrevouts ‖ hashSequence ‖ outpoint(36)
             ‖ varint(len(sc_m)) ‖ sc_m ‖ amount(8 LE) ‖ nSequence(4 LE) ‖ hashOutputs ‖ nLockTime(4 LE) ‖ 01000000 )
sc_0 = whole script (offset 0)
sc_m = script[after the m-th OP_CODESEPARATOR :]   m = 1..9
```
Separator ends (byte offsets where sc_m begins): `[0, 1828, 1843, 1858, 1873, 1888, 1903, 1918, 1933, 1948]`.
sc_9 = `ad ad 21 <pub33> ac` (37 bytes). The digest as a number is the 32-byte SHA256d output read **big-endian**
(no byte reversal), as secp256k1 reads msg32. Reduce mod N before arithmetic.

Preimage lengths are fixed by the lock (independent of inputs/outputs count): `156 + varint + len(sc_m)`:
2,144 (D_0), 314, 299, 284, 269, 254, 239, 224, 209, 194 (D_9).

### 3.2 Position i uses z1 = D_i, z0 = D_{i+1}

```
d   = (z0 - z1) / k = 2·(z0 - z1)  mod N
t   = d + e·s_j      mod N,   e ∈ {+1, -1}
u   = min(t, N - t)           # must satisfy a(D_i) <= u <= L(D_i)
c   = e·s_j·k        mod N    # e·s_j·R = c·G
A   = ((c - z1)·r_inv mod N)·G
B   = ((-c - z0)·r_inv mod N)·G
T   = DER(r, u) ‖ 01
Σ   = DER(r, s_j) ‖ 01        # committed
```
If A or B would be the point at infinity (scalar 0), the reference returns None: treat the nonce as a miss
(probability ~2^-256). `sign_of(z0, z1, s, D)` returns the e that passes or 0. Verify-by-hand identity:
`s^-1(z1·G + r·A) = e·R` and `u^-1(z1·G + r·B) = ∓R`, so all x-coordinates equal r.

The ordinary signature signs **D_9** (= z0 of position 8): ordinary ECDSA, RFC6979, low-s, DER + `01`, with the
ordinary key. All signatures in the witness are SIGHASH_ALL; Goldfish must use ALL.

### 3.3 The ordinary signature can be made last, by another party

Yes. No digest commits to any witness item, and D_9 depends only on: version, all outpoints, all sequences, this
outpoint, sc_9 (= `adad21<pub>ac`, which Goldfish rebuilds from its key), amount, this nSequence, all outputs,
nLockTime. So: Dove finishes the search, builds every other witness item, and sends Goldfish the final unsigned tx
(locktime and sequence set) plus the amount (PSBT `witness_utxo`). Goldfish recomputes D_9 and signs. Inserting the
signature changes no digest. Confirmed on the mainnet vector: the ordinary signature verifies against D_9 computed
from the final tx alone.

## 4. Search

### 4.1 Nonce (`p2wsh.LOCKTIME_START/COUNT`, `p2wsh.Lock.search`, `solver.search`)

* Tx version 2. Locktime: `500,000,000 ≤ lt < 500,000,000 + 2^29` (= 1,036,870,912); interpreted as a timestamp
  (1985–2002), always in the past, so always final.
* Sequence: `0x80000000 | seq`, seq = 1, 2, 3, ... (bit 31 = BIP68 disabled; the value is < 0xfffffffe so nLockTime
  is enforced and BIP125 RBF is signalled). **Cap seq below 0x7ffffffe** (the reference loops to 2^31−1, which would
  reach 0xffffffff and make the locktime ignored; unreachable in practice).
* Order in the reference: sequence outer, locktime inner. Any order or partitioning across threads is valid; only
  "which hit is found first" changes. A job = one sequence number (changes hashSequence + nSequence, so all
  preimages) × 2^29 locktimes. Level 88 needs ~1,770 sequence numbers on average.

### 4.2 Per-try work and midstates (`solver._digest_block`, `search.cu: gate_digest`)

Only the strictest position (position 0, D_0 = 55/56) is tested per try, from D_0 and D_1. Per job precompute, for each
of the 10 preimages: SHA-256 midstate up to the block holding the locktime (`cut = (len − 8)//64·64`), the
locktime's byte offset `at = len − 8 − cut` in that block, and the working variables after the rounds of the
`at//4` words in front of it.

| digest | preimage | locktime block | rounds skipped | blocks a try | outer hash |
|---|---|---|---|---|---|
| D_0 | 2,144 B | 33 (bytes 2112..2175), at = 24 (word-aligned) | 6 | 1 (padding fits in it) | 1 |
| D_1 | 314 B | 4 (256..319), at = 50 (straddles words 12/13) | 12 | 2; the 2nd is padding only, constant: precompute its W+K schedule | 1 |

So a try is about 5 SHA-256 compressions (2 inner for D_0/D_1's locktime blocks with some rounds skipped, 1 constant
padding block, 2 outer of a 32-byte message). The other 8 digests are computed only on a position-0 hit
(probability ≈ 79 · p_exact(D_0): 2^-24.7 at level 80, 2^-32.7 at level 88).

### 4.3 Test and sorted lookup (`p2wsh.Lock.matches`, `search.cu: pool_candidate`)

```
table = sorted((v, j, e) for j, s in enumerate(scalars) for v, e in ((s, +1), (N - s, -1)))   # 158 keys
d = 2·(z0 - z1) mod N
x = (-d) mod N
i = bisect_left(keys, x)
check keys[i-1], keys[i] (and keys[0], keys[157] for the wrap):  t = d + v mod N,  a <= min(t, N-t) <= L
```
At most one key passes (rule 3). The solver writes it the other way round (`t = base − v`, looking up `d` itself),
which is the same test because the key set is symmetric. Cheap prefilter the reference uses on CPU: compare top
32/64 bits before the 256-bit test (`cpu_wide.h`; Python's `near_keys` prefix set).

### 4.4 Full check after a position-0 hit (`PinLock.try_tx` → `assign`)

1. Compute D_2..D_9. Positions in order of strictness (position 0 first, then 1..8); for each, the one candidate
   `(j, e)` or fail.
2. All 9 entries distinct (the CUDA/CPU solver checks only this much; Python then drops ~5% of solver hits).
3. `picks` (below) succeeds: every pin has an entry and it is not a later position's entry.
4. `arrangements(...) ≤ 120`. With exactly one candidate per position there is nothing to search; `assign`'s DFS
   reduces to these checks.
5. Build items; any A/B at infinity → miss.

If any step fails, continue with the next nonce.

### 4.5 Picks and pins (`p2wsh_pins.picks`)

```python
def picks(n, k, entries):          # entries[i] = 0-based entry of position i; place 0 = C_1
    pool, idx, tags = list(range(n)), [], []
    for i, e in enumerate(entries):
        if e not in pool: return None
        d = pool.index(e); pool.pop(d); idx.append(d)          # idx_i = depth among those left
        if i < k:
            if d + i >= len(pool) or pool[d + i] in entries[i + 1:]: return None
            tags.append(pool.pop(d + i))                       # pin entry: i places below, after removing e
    return idx, tags
```
`tag_i = SHA256(Σ_{tags[i]})`.

### 4.6 Arrangement count (`p2wsh_pins.arrangements`), exact, memoized

```python
def arrangements(n, h, k, gates, tags):
    gates, tags = frozenset(gates), frozenset(tags)
    @functools.lru_cache(None)
    def go(used, shown):
        i = len(used)
        if i == k: return math.factorial(h - k)               # unpinned positions permute freely
        gone = used | shown; total = 0
        for g in gates - used:
            at, skip = g + 1, i                                # the entry i places below g among those left
            while at < n and (at in gone or skip):
                if at not in gone: skip -= 1
                at += 1
            if at < n and at in tags - shown: total += go(used | {g}, shown | {at})
        return total
    return go(frozenset(), frozenset())
```
Release a witness only if the result ≤ μ = 120. The fraction of otherwise-valid solutions kept is f = `KEPT[(79, 9,
4)] = 0.952` (sampled, 20,000 runs); it only affects expected time, not security.

Expected tries (`PinLock.owner_tries`): `W = 78·75·72·69·71·70·69·68·67 ≈ 2^55.33`, `θ = f · W · Π p_exact(D_i)`,
tries = 1/θ: 2^31.79 (level 80), 2^39.79 (level 88). Geometric: about half finish within 70% of the mean, about 1 in
20 takes 3× the mean or more (`docs/pqsb-app.md`).

### 4.7 Measured rates (CPU first)

All mode 4 (this search). From `docs/opt-cpu.md`, `docs/pins.md`, `solver/README.md`, `qsb2/estimates.py`.

| machine | build | tries/s | |
|---|---|---|---|
| 4 vCPU Xeon 2.1 GHz (AVX-512, SHA-NI), 4 threads | `search_shani_cpu`, 16 lanes AVX-512 | **42.1 M** (median of 5: 38.1–43.0) | level 64 lengths |
| same | `search_cpu`, 16 lanes (no SHA-NI) | 37.3 M | |
| same | 8 lanes (AVX2), forced | 13.6 M | |
| same | 4 lanes (SSE2), forced | 5.4 M | |
| same | 1 lane with SHA-NI | 12.1 M | |
| same | 1 lane plain C | 3.98 M | |
| same | before vectorizing | 6.25 M | |
| same, whole spends at level 80 (pins, real lengths) | CPU build, 4 cores | 2^31.37 in 58 s, 2^31.12 in 51 s, 2^30.10 in 27 s → **≈ 43–48 M** | measured end to end |
| same, unpinned level 68 spend | `search_shani_cpu` | 2^26.2 in 1.8 s ≈ 42 M | |
| Apple M3, 8 CPU cores | `search_armsha_cpu`, **old** build (before the vectorizing) | 16–18 M | ARM not re-measured |
| Apple M3, 10-core GPU | `search_metal` | 51.6 M | |
| RTX 5090 | CUDA | 3.83–4.05 G | |

So ≈ **10.5 M tries/s per x86 core** with 16-lane AVX-512 SHA-256, ≈ 3.4 M/core with AVX2. Estimates from these:
level 80 ≈ 90 s on the 4 AVX-512 cores (3.7·10^9 / 42.1 M); level 88 ≈ 6.3 h on the same 4 cores, ≈ 1.6 h on 16
such cores, ≈ 5 h on 16 AVX2-only cores. Level 88 on CPU is hours, not minutes; level 80 is minutes.

What makes it fast (port these): many tries per vector register (lanes = locktimes), midstates per job, skipped
rounds before the locktime word, precomputed schedule of the constant padding block, prefilter on top words, work
handed out in pieces of 2,048 tries from a shared counter (gained ~25% on 4 threads over static shares).

### 4.8 Witness assembly after a hit

Set locktime/sequence on the tx; compute D_0..D_9; for each position (T, A, B) from 3.2; `picks` → `idx`, pin
entries; tags; arrange as 2.2 with `ordinary_sig` left for Goldfish. Before releasing, Dove should run a script
interpreter (or at least re-verify the 36 PQ signature checks, all picks/hashes and the relay limits) on the
finished spend.

## 5. Transaction shape and limits

* **Inputs:** the reference builds exactly **one input**, the vault, at index 0 (`p2wsh_build_spend`). BIP143 would
  allow other inputs (hashPrevouts/hashSequence fixed before the search, other inputs signed after it; preimage
  lengths are unchanged), but that is untested; two PQSB inputs would need two searches. v1: one input.
* **Outputs:** the reference builds one output (`amount − fee`). Any outputs are committed via hashOutputs and fixed
  before the search; the preimage length does not change, so a change output costs nothing in the search. Untested
  but structurally safe. Change should go to a fresh vault.
* **One spend per lock, ever.** A second, different witness shows more openings and voids the bound
  (`security.md`, "One use"). Consequences: **no RBF** fee bumps (a bump is a new search with new openings); bump
  only by CPFP on an output. Persist the released witness and rebroadcast that exact one. A lock address funded twice
  cannot be spent twice safely: each receive gets a new lock (`pqsb-app.md`: "Each payment takes a new vault").
  Goldfish is stateless, so **Dove** must enforce this.
* **Relay limits** (`model.p2wsh_relay_rules`): script ≤ 3,600 B; ≤ 100 witness items before the script; each ≤
  80 B; plus 201 ops and low-s/strict DER/compressed keys. All hold (mainnet spend relayed by ordinary nodes).
* **Size:** level 88 to a P2WPKH output: 1,060 vB, weight 4,238 (mainnet). `PinLock.spend_vsize` (upper bound, all
  items at max length) = 1,060 (level 88) / 1,061 (level 80) to P2WPKH; +12 vB for a P2WSH/P2TR output; +31/43 vB per
  extra output. Non-witness part: 82 B with one P2WPKH output. Compute the fee from the upper bound **before** the
  search (`a.fee < most − 1` refused); a spend 7 vB under the floor was once refused at 1 sat/vB.
* **Min amount:** output ≥ dust (`tx.dust`: 330 sats for any segwit output, 546 legacy) and fee ≥ ~1,061 sats at
  1 sat/vB, so the vault needs ≥ ~1,400 sats; realistically much more at real fee rates.

## 6. Test vectors and code to port

### 6.1 Mainnet vector (no secrets): `app/mainnet/pins-88-1-funding.hex`, `pins-88-1-spend.hex`

This is the exact layout (N=79, h=9, c=4, μ=120, level 88). `p2wsh-*.hex` and `p2wsh-2-*.hex` are the older **unpinned**
90-commitment layout with a clamp (not ours); `legacy-*` is the other mode.

* Funding `0f48e4ae9a71dc1848fe33c69057a09d33b640bb22e38e91bcf74565cc14266a` output 11, 31,614 sats,
  spk `0020942af49d0c8f80746b640b893213252c7104a29b10c9ae4d9012f2c73d9b7e52`.
* Spend `fa160ab0659890d7d6945f63fd84448b074f1592d476b4fed931254778cd57b4`: version 2, 1 input, nSequence
  `0x8000045e` (seq 1118), nLockTime 873,553,473, one output 29,494 sats to
  `0014442ccb9b5b369b49fc5aa3ca5671f8dd3442a8fd`; 51 witness elements; script 1,985 B, SHA256 =
  `942af49d…7e52`; ordinary pub `027c4e091adfe3379fac07c742f7dca8c1761a08aa030ea3d256a9b9e567bd1a3c`.
* Expected digests (BIP143, ALL, amount 31,614), recomputed independently:

```
D_0 918fe898234a7814d1b3bac62dd31b1d2d4f3fefd62e47fb62006cedbea06973
D_1 9ee450017b204c6dc01f64a893abc7398a6ca44315d4352078adde329a29134a
D_2 98162270ff675d050306ad708b96be099456d22dab8ce464cd93677967036913
D_3 8b9c17ca7231563e4a34b8bfeea88cc8955690691b84271c1829e45a2efb9aaf
D_4 be78ac1411fe7710a44c0b190ba6209b17e4179959ed52ed162c6d7882270304
D_5 05c7b8ea99d6c5560c38b61be84f956ef945b49a2451e45395e9c062f547e148
D_6 84bf54b789c3a82a74ad251233634d5144f7ac9d64674de4abfd879ce8eaeeae
D_7 49c6fbbf677b9fa11b71e336ffe1cb47760718a3eafd43d75350261d11ab2dcd
D_8 53af9bb88d0658e43436e26fb675fadb77e005da2b515eedbce718001764f706
D_9 7600b35ec4f19eb6794acdc3258c697c4c8a3934153a27bebe8e96df1d3689fa
```
* Witness indexes, positions 0..8: `76, 22, 30, 44, 30, 62, 61, 50, 26` → entries (0-based, 0 = C_1)
  `76, 22, 32, 48, 33, 69, 68, 57, 28`; pin entries `77, 24, 35, 52`; arrangements = 120; signs e =
  `-1, +1, +1, -1, +1, +1, +1, -1, -1`; T lengths `55, 59×8`. Every HASH160(Σ_i) equals its picked commitment;
  RIPEMD160(tag_i) equals its pin's commitment; all 36 PQ checks and the ordinary signature verify.

Tests to write from it (mirrors `tests/pins.py: mainnet_spend`): parse script → 79 commitments + pub → rebuild with our
`script_of` and compare bytes; recompute the 10 digests; verify the 37 signatures; re-derive picks/pins from the
indexes; arrangements == 120; one satoshi less in the output → a digest changes → refused.

### 6.2 Vectors with secrets

The repo commits **no** lock file with scalars. To cross-check key generation → script → search → witness, generate
one with the reference at test lengths (all 59 bytes: ~100 tries in Python), e.g. `PinLock.level(80, test=True)` +
`search` + `witness` as in `tests/pins.py: whole_lock`, dump scalars/key/tx/witness to JSON, and run it in a
sandbox. Not done here (read-only study). Our own Rust/C++ can also share a deterministic-derivation vector between
Dove and Goldfish (same seed → same script hex and address).

### 6.3 Reference functions to port

| function | path | used by |
|---|---|---|
| `bounds`, `sign_of`, `items`, `p_exact`, `near_keys` (optional), `K`, `KINV`, `r` | `app/qsb2/predicate.py` | both |
| `der`, `der_int`, `compress`, `sign` (RFC6979, low-s) | `app/qsb2/ecc.py` | both (use libsecp256k1/libwally) |
| `push`, `num`, `encode_num`, `hash160`, `count_ops`, `separators_after`, `is_strict_der` | `app/qsb2/script.py` | both |
| `Tx.bip143_preimage`, `bip143_digest`, `SEQ_NO_RELATIVE`, `p2wsh_address`, `dust` | `app/qsb2/tx.py` | both |
| `Lock.generate`, `check_setup`, `_table`, `matches`, `digests`, `items_ok`, `LOCKTIME_START/COUNT` | `app/qsb2/p2wsh.py` | gen: Goldfish; rest: Dove |
| `LEVELS`, `KEPT`, `script_of`, `picks`, `arrangements`, `PinLock.try_tx/assign/witness/spend_vsize/owner_tries` | `app/qsb2/p2wsh_pins.py` | `script_of`: both; rest: Dove |
| `job`, `_digest_block`, `search`, `launch_tries` | `app/qsb2/solver.py` | Dove |
| `gate_digest`, `length_window`, `pool_candidate`; vector SHA in `cpu_wide.h` | `app/solver/search.cu`, `cpu_wide.h` | Dove |
| `p2wsh_relay_rules` | `app/qsb2/model.py` | Dove |
| `mainnet_spend`, `whole_lock`, `spend_sizes`, `picks_against_the_script` | `app/tests/pins.py` | test templates |

## 7. Open points and ambiguities

1. **The openings must leave Goldfish for the search.** The lookup needs every s_j itself (79 scalars = all
   openings); there is no blinded form. So at spend time Dove holds all openings. Classical security is unaffected
   (the ordinary key never leaves Goldfish), but against a quantum attacker who has also compromised Dove during
   the spend window, the PQ layer is gone: Shor on the ordinary key once the script is broadcast, plus the owner's
   own 2^31.8 / 2^39.8 search with all openings. Before spend time, nothing secret is on Dove. Document this as
   the trust model; Dove should wipe the scalars after broadcast.
2. **Paper vs code nonce:** §6 step 1 and the fees subsection (`sec:fees`) describe a 32-byte `OP_RETURN` nonce output; the code (and the
   mainnet spend) use nLockTime + nSequence and no extra output. Follow the code.
3. **f = 0.952** is sampled, not derived; it only moves the expected time.
4. **Review status** (`pins.md`): "Two sessions built and counted this and agree. Nobody else has looked at it."
   The paper's argument that every accepting witness follows the pool rule is not machine-checked. The paper's own
   resource count matches the script byte for byte.
5. **Upper sequence bound** (4.1) and **A/B at infinity** (3.2) are unhandled edge cases in the reference.
6. **Multi-input / change outputs** are structurally fine for BIP143 but were never tested by the reference.
7. CPU rates are from one 4-vCPU cloud Xeon; ARM after the vectorizing was never run, and per-core numbers on a
   desktop are extrapolations.
