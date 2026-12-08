//! A one-time hash-based vault in standard P2WSH: Espresso Systems' PQSB-segwit
//! lock with pins (79 commitments, 9 positions, 4 pins), as it was spent on
//! mainnet. Spending it reveals 9 of 79 committed secrets, found by searching
//! the transaction's locktime and sequence, plus one ordinary ECDSA signature.
//! Experimental and unreviewed; the byte layout and every rule here are in
//! `firmware/docs/pqsb-vault-spec.md`.
//!
//! Who holds what: Goldfish derives the secrets and the ordinary key from its
//! seed. For a spend it hands Dove the 79 secrets (`Secrets`); Dove runs the
//! search (`search`) and builds the witness; Goldfish then signs the final
//! transaction's last digest with the ordinary key, which never leaves it.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};

use bdk_wallet::bitcoin::bip32::{ChildNumber, Xpriv};
use bdk_wallet::bitcoin::consensus::encode::{serialize, VarInt};
use bdk_wallet::bitcoin::hashes::{hash160, ripemd160, sha256, sha256d, Hash};
use bdk_wallet::bitcoin::secp256k1::{
    ecdsa::Signature, All, Message, PublicKey, Scalar, Secp256k1, SecretKey,
};
use bdk_wallet::bitcoin::{absolute, Sequence, Transaction, Witness};
use sha2::digest::generic_array::GenericArray;

// ------------------------------------------------------------ parameters

/// Commitments in the script.
pub const N_COMMIT: usize = 79;
/// Positions (revealed openings) a spend has.
pub const POSITIONS: usize = 9;
/// The first `PINS` positions are pinned.
pub const PINS: usize = 4;
/// A spend is released only with at most this many arrangements, (h − c)!.
pub const MAX_ARRANGEMENTS: u64 = 120;
/// Length of T at every position after the first.
const LATER_LEN: u8 = 59;
/// First position's T length for an 80-bit forgery target; each byte less
/// adds 8 bits and multiplies the search by 256.
pub const LEVEL_80: u8 = 56;
pub const LEVEL_88: u8 = 55;
/// The script's size, whatever the level.
pub const SCRIPT_LEN: usize = 1985;
/// Witness items before the script.
pub const WITNESS_ITEMS: usize = 5 * POSITIONS + PINS + 1;

/// The nonce: locktime runs over [START, START + 2^29) (timestamps in
/// 1985–2002, so always final), sequence is `0x80000000 | seq` for seq ≥ 1.
pub const LOCKTIME_START: u32 = 500_000_000;
pub const LOCKTIME_COUNT: u64 = 1 << 29;
const SEQ_FLAG: u32 = 0x8000_0000;
/// Stay clear of 0xffffffff, which would turn the locktime off.
const SEQ_MAX: u32 = 0x7fff_fffd;

/// x(k·G) for k = (N+1)/2, the r of every signature in the script.
const R_BYTES: [u8; 21] = [
    0x3b, 0x78, 0xce, 0x56, 0x3f, 0x89, 0xa0, 0xed, 0x94, 0x14, 0xf5, 0xaa, 0x28, 0xad, 0x0d, 0x96,
    0xd6, 0x79, 0x5f, 0x9c, 0x63,
];

// ------------------------------------------------------------ numbers mod N

/// 256-bit unsigned, little-endian u64 limbs.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub struct U256([u64; 4]);

/// secp256k1's group order.
const N: U256 = U256([
    0xBFD2_5E8C_D036_4141,
    0xBAAE_DCE6_AF48_A03B,
    0xFFFF_FFFF_FFFF_FFFE,
    0xFFFF_FFFF_FFFF_FFFF,
]);

impl U256 {
    pub const ZERO: U256 = U256([0; 4]);

    pub fn from_be(b: &[u8; 32]) -> U256 {
        let mut l = [0u64; 4];
        for (i, limb) in l.iter_mut().enumerate() {
            let at = 32 - 8 * (i + 1);
            *limb = u64::from_be_bytes(b[at..at + 8].try_into().unwrap());
        }
        U256(l)
    }

    /// Big-endian bytes of up to 32 bytes, left-padded.
    pub fn from_be_slice(b: &[u8]) -> U256 {
        let mut full = [0u8; 32];
        full[32 - b.len()..].copy_from_slice(b);
        U256::from_be(&full)
    }

    pub fn to_be(self) -> [u8; 32] {
        let mut b = [0u8; 32];
        for i in 0..4 {
            let at = 32 - 8 * (i + 1);
            b[at..at + 8].copy_from_slice(&self.0[i].to_be_bytes());
        }
        b
    }

    fn pow2(k: u32) -> U256 {
        let mut l = [0u64; 4];
        l[(k / 64) as usize] = 1u64 << (k % 64);
        U256(l)
    }

    fn add(self, o: U256) -> (U256, bool) {
        let mut r = [0u64; 4];
        let mut carry = false;
        for i in 0..4 {
            let (s1, c1) = self.0[i].overflowing_add(o.0[i]);
            let (s2, c2) = s1.overflowing_add(carry as u64);
            r[i] = s2;
            carry = c1 || c2;
        }
        (U256(r), carry)
    }

    fn sub(self, o: U256) -> (U256, bool) {
        let mut r = [0u64; 4];
        let mut borrow = false;
        for i in 0..4 {
            let (s1, b1) = self.0[i].overflowing_sub(o.0[i]);
            let (s2, b2) = s1.overflowing_sub(borrow as u64);
            r[i] = s2;
            borrow = b1 || b2;
        }
        (U256(r), borrow)
    }

    fn is_zero(self) -> bool {
        self.0 == [0; 4]
    }

    fn is_odd(self) -> bool {
        self.0[0] & 1 == 1
    }

    /// Reduce a value below 2^256 mod N (one subtraction is enough).
    pub fn reduce(self) -> U256 {
        if self >= N {
            self.sub(N).0
        } else {
            self
        }
    }

    fn add_mod(self, o: U256) -> U256 {
        let (r, c) = self.add(o);
        if c || r >= N {
            r.sub(N).0
        } else {
            r
        }
    }

    fn sub_mod(self, o: U256) -> U256 {
        let (r, b) = self.sub(o);
        if b {
            r.add(N).0
        } else {
            r
        }
    }

    fn neg_mod(self) -> U256 {
        if self.is_zero() {
            self
        } else {
            N.sub(self).0
        }
    }

    /// self / 2 mod N, i.e. self · k.
    fn half_mod(self) -> U256 {
        let (v, carry) = if self.is_odd() { self.add(N) } else { (self, false) };
        let mut r = [0u64; 4];
        for i in 0..4 {
            let hi = if i == 3 { carry as u64 } else { v.0[i + 1] & 1 };
            r[i] = (v.0[i] >> 1) | (hi << 63);
        }
        U256(r)
    }

    /// min(self, N − self): the low-s form.
    fn low(self) -> U256 {
        let neg = self.neg_mod();
        if neg < self {
            neg
        } else {
            self
        }
    }

    /// Minimal big-endian bytes (no leading zeros; zero is empty).
    fn minimal_be(self) -> Vec<u8> {
        let b = self.to_be();
        let first = b.iter().position(|&x| x != 0).unwrap_or(32);
        b[first..].to_vec()
    }
}

impl PartialOrd for U256 {
    fn partial_cmp(&self, o: &U256) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}

impl Ord for U256 {
    fn cmp(&self, o: &U256) -> std::cmp::Ordering {
        for i in (0..4).rev() {
            match self.0[i].cmp(&o.0[i]) {
                std::cmp::Ordering::Equal => continue,
                x => return x,
            }
        }
        std::cmp::Ordering::Equal
    }
}

/// The window of u = min(t, N − t) for which T has exactly `len` bytes.
fn bounds(len: u8) -> (U256, U256) {
    let b = (len as u32) - 28;
    let a = U256::pow2(8 * b - 9);
    let l = U256::pow2(8 * b - 1).sub(U256([1, 0, 0, 0])).0;
    (a, l)
}

fn r_value() -> U256 {
    U256::from_be_slice(&R_BYTES)
}

fn secp() -> &'static Secp256k1<All> {
    static S: OnceLock<Secp256k1<All>> = OnceLock::new();
    S.get_or_init(Secp256k1::new)
}

fn scalar(v: U256) -> Scalar {
    Scalar::from_be_bytes(v.to_be()).expect("below N")
}

/// r⁻¹ mod N, by r^(N−2).
fn r_inv() -> U256 {
    static R: OnceLock<U256> = OnceLock::new();
    *R.get_or_init(|| {
        let r = SecretKey::from_slice(&r_value().to_be()).unwrap();
        let e = N.sub(U256([2, 0, 0, 0])).0;
        let mut acc: Option<SecretKey> = None;
        for bit in (0..256).rev() {
            if let Some(a) = acc {
                let sq = a.mul_tweak(&Scalar::from(a)).unwrap();
                acc = Some(sq);
            }
            if (e.0[bit / 64] >> (bit % 64)) & 1 == 1 {
                acc = Some(match acc {
                    None => r,
                    Some(a) => a.mul_tweak(&Scalar::from(r)).unwrap(),
                });
            }
        }
        U256::from_be(&acc.unwrap().secret_bytes())
    })
}

/// a·b mod N for nonzero results; None when either is zero.
fn mul_mod(a: U256, b: U256) -> Option<U256> {
    let k = SecretKey::from_slice(&a.to_be()).ok()?;
    let p = k.mul_tweak(&scalar(b)).ok()?;
    Some(U256::from_be(&p.secret_bytes()))
}

fn point(k: U256) -> Option<[u8; 33]> {
    let sk = SecretKey::from_slice(&k.to_be()).ok()?;
    Some(PublicKey::from_secret_key(secp(), &sk).serialize())
}

// ------------------------------------------------------------ encodings

fn der_int(v: U256) -> Vec<u8> {
    let mut b = v.minimal_be();
    if b.is_empty() || b[0] & 0x80 != 0 {
        b.insert(0, 0);
    }
    b
}

/// DER signature (r, s) with the SIGHASH_ALL byte.
fn der_sig(r: U256, s: U256) -> Vec<u8> {
    let (ri, si) = (der_int(r), der_int(s));
    let mut out = vec![0x30, (4 + ri.len() + si.len()) as u8, 0x02, ri.len() as u8];
    out.extend(ri);
    out.push(0x02);
    out.push(si.len() as u8);
    out.extend(si);
    out.push(0x01);
    out
}

/// The committed opening Σ_j = (r, s_j), 60 bytes.
pub fn opening(s: U256) -> Vec<u8> {
    der_sig(r_value(), s)
}

fn push_num(out: &mut Vec<u8>, v: usize) {
    match v {
        0 => out.push(0x00),
        1..=16 => out.push(0x50 + v as u8),
        17..=0x7f => out.extend([0x01, v as u8]),
        _ => unreachable!("depths here stay below 128"),
    }
}

/// A script number as a witness item: 0 is empty.
fn num_item(v: usize) -> Vec<u8> {
    match v {
        0 => vec![],
        1..=0x7f => vec![v as u8],
        _ => unreachable!(),
    }
}

// ------------------------------------------------------------ the lock

/// What anyone may see once the script is shown: 79 commitments, the
/// ordinary public key and the first position's length.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Lock {
    /// C_1..C_79; index e is entry e, place 0 of the pool is C_1.
    pub commits: Vec<[u8; 20]>,
    pub pubkey: [u8; 33],
    pub first_len: u8,
}

const OP_2DROP: u8 = 0x6d;
const OP_OVER: u8 = 0x78;
const OP_PICK: u8 = 0x79;
const OP_ROLL: u8 = 0x7a;
const OP_ADD: u8 = 0x93;
const OP_SIZE: u8 = 0x82;
const OP_EQUALVERIFY: u8 = 0x88;
const OP_RIPEMD160: u8 = 0xa6;
const OP_HASH160: u8 = 0xa9;
const OP_CODESEPARATOR: u8 = 0xab;
const OP_CHECKSIG: u8 = 0xac;
const OP_CHECKSIGVERIFY: u8 = 0xad;

impl Lock {
    pub fn lengths(&self) -> [u8; POSITIONS] {
        let mut l = [LATER_LEN; POSITIONS];
        l[0] = self.first_len;
        l
    }

    /// The witness script, 1,985 bytes (spec §2.1).
    pub fn script(&self) -> Vec<u8> {
        let n = N_COMMIT;
        let mut s = Vec::with_capacity(SCRIPT_LEN);
        for c in self.commits.iter().rev() {
            s.push(0x14);
            s.extend_from_slice(c);
        }
        for i in 0..POSITIONS {
            if i < PINS {
                push_num(&mut s, n + 2 * i);
                s.extend([OP_PICK, OP_ROLL]);
                push_num(&mut s, n + 2 * i + 2);
                s.extend([OP_PICK, OP_HASH160, OP_EQUALVERIFY]);
                push_num(&mut s, n + 2 * i - 1);
                s.push(OP_ROLL);
                if i > 0 {
                    push_num(&mut s, i);
                    s.push(OP_ADD);
                }
                s.push(OP_ROLL);
                push_num(&mut s, n + 2 * i + 3);
                s.extend([OP_ROLL, OP_RIPEMD160, OP_EQUALVERIFY]);
            } else {
                push_num(&mut s, n + 3 * i - PINS);
                s.extend([OP_ROLL, OP_ROLL]);
                push_num(&mut s, n + 3 * i - PINS + 1);
                s.extend([OP_PICK, OP_HASH160, OP_EQUALVERIFY]);
            }
        }
        for _ in 0..(n - POSITIONS - PINS) / 2 {
            s.push(OP_2DROP);
        }
        for len in self.lengths() {
            s.extend([OP_OVER, 0x53, OP_PICK, OP_CHECKSIGVERIFY, 0x53, OP_PICK, OP_SIZE]);
            push_num(&mut s, len as usize);
            s.extend([OP_EQUALVERIFY, OP_OVER, OP_CHECKSIGVERIFY, OP_CODESEPARATOR]);
            s.extend([OP_CHECKSIGVERIFY, OP_CHECKSIGVERIFY]);
        }
        s.push(0x21);
        s.extend_from_slice(&self.pubkey);
        s.push(OP_CHECKSIG);
        debug_assert_eq!(s.len(), SCRIPT_LEN);
        s
    }

    /// Read a lock back from its script; only scripts this module would
    /// write are accepted.
    pub fn parse(script: &[u8]) -> Result<Lock, String> {
        if script.len() != SCRIPT_LEN {
            return Err(format!("not a vault script ({} bytes)", script.len()));
        }
        let mut commits = Vec::with_capacity(N_COMMIT);
        for k in (0..N_COMMIT).rev() {
            let at = 21 * k;
            commits.push(script[at + 1..at + 21].try_into().unwrap());
        }
        let first_len = script[1815 + 8];
        let pubkey: [u8; 33] = script[SCRIPT_LEN - 34..SCRIPT_LEN - 1].try_into().unwrap();
        let lock = Lock { commits, pubkey, first_len };
        if !(LEVEL_88..=LATER_LEN).contains(&first_len) || lock.script() != script {
            return Err("not a vault script".into());
        }
        PublicKey::from_slice(&pubkey).map_err(|e| e.to_string())?;
        Ok(lock)
    }

    pub fn script_pubkey(&self) -> bdk_wallet::bitcoin::ScriptBuf {
        let h = sha256::Hash::hash(&self.script());
        let mut spk = vec![0x00, 0x20];
        spk.extend_from_slice(h.as_byte_array());
        bdk_wallet::bitcoin::ScriptBuf::from_bytes(spk)
    }

    /// Byte offsets where each digest's scriptCode starts: 0, then after each
    /// of the 9 separators.
    fn code_starts() -> [usize; POSITIONS + 1] {
        let mut at = [0usize; POSITIONS + 1];
        for (i, a) in at.iter_mut().enumerate().skip(1) {
            *a = 1815 + 15 * (i - 1) + 13;
        }
        at
    }
}

/// The secrets behind a lock: what Goldfish hands over for a spend.
#[derive(Clone)]
pub struct Secrets {
    /// s_1..s_79, entry order.
    pub scalars: Vec<U256>,
}

impl Secrets {
    /// Rules every lock must meet (spec §1.3); also run on secrets that
    /// arrive from Goldfish.
    pub fn check(&self, lock: &Lock) -> Result<(), String> {
        if self.scalars.len() != N_COMMIT || lock.commits.len() != N_COMMIT {
            return Err("need 79 secrets".into());
        }
        let (_, l59) = bounds(LATER_LEN);
        let top = N.sub(U256([1, 0, 0, 0])).0.half_mod_floor();
        let mut signed = Vec::with_capacity(2 * N_COMMIT);
        for (j, &s) in self.scalars.iter().enumerate() {
            if s <= l59 || s > top {
                return Err(format!("secret {} out of range", j + 1));
            }
            if hash160::Hash::hash(&opening(s)).to_byte_array() != lock.commits[j] {
                return Err(format!("secret {} doesn't match its commitment", j + 1));
            }
            signed.push(s);
            signed.push(s.neg_mod());
        }
        signed.sort();
        let gap = l59.add(l59).0;
        for w in signed.windows(2) {
            if w[1].sub(w[0]).0 <= gap {
                return Err("secrets too close together".into());
            }
        }
        let wrap = signed[0].add(N.sub(signed[2 * N_COMMIT - 1]).0).0;
        if wrap <= gap {
            return Err("secrets too close together".into());
        }
        Ok(())
    }
}

impl U256 {
    /// floor(self / 2), plain integer.
    fn half_mod_floor(self) -> U256 {
        let mut r = [0u64; 4];
        for i in 0..4 {
            let hi = if i == 3 { 0 } else { self.0[i + 1] & 1 };
            r[i] = (self.0[i] >> 1) | (hi << 63);
        }
        U256(r)
    }
}

// ------------------------------------------------------------ derivation

/// Prototype derivation path purpose; not settled, will change.
pub const PURPOSE: u32 = 8080;

/// Secrets and ordinary key of vault `index`, from the wallet's root key.
/// The ordinary key and the secrets come from sibling hardened branches, so
/// the ordinary key (whose public key every spend shows, and which Shor's
/// algorithm would break) says nothing about the secrets.
///
/// m/8080'/coin'/index'/0' is the ordinary key; m/8080'/coin'/index'/1'
/// keys an HMAC-SHA512 that places each secret in a cell of its own (the
/// reference's construction, spec §1.3), with no rejection for spacing.
pub fn derive(root: &Xpriv, coin: u32, index: u32, first_len: u8) -> (Lock, Secrets, SecretKey) {
    let h = |i: u32| ChildNumber::from_hardened_idx(i).unwrap();
    let base = [h(PURPOSE), h(coin), h(index)];
    let key_path: Vec<_> = base.iter().copied().chain([h(0)]).collect();
    let prf_path: Vec<_> = base.iter().copied().chain([h(1)]).collect();
    let key = root.derive_priv(secp(), &key_path).unwrap().private_key;
    let prf_key = root.derive_priv(secp(), &prf_path).unwrap().private_key.secret_bytes();
    let scalars = derive_scalars(&prf_key);
    let pubkey = PublicKey::from_secret_key(secp(), &key).serialize();
    let commits = scalars.iter().map(|&s| hash160::Hash::hash(&opening(s)).to_byte_array()).collect();
    let lock = Lock { commits, pubkey, first_len };
    let secrets = Secrets { scalars };
    secrets.check(&lock).expect("derived secrets meet the rules");
    (lock, secrets, key)
}

fn prf(key: &[u8; 32], label: &str, i: u32, attempt: u32) -> [u8; 64] {
    use bdk_wallet::bitcoin::hashes::{hmac, sha512, HashEngine};
    let mut e = hmac::HmacEngine::<sha512::Hash>::new(key);
    e.input(b"goldfish/pqsb/");
    e.input(label.as_bytes());
    e.input(&i.to_be_bytes());
    e.input(&attempt.to_be_bytes());
    hmac::Hmac::<sha512::Hash>::from_engine(e).to_byte_array()
}

/// The cell layout of spec §1.3 for 79 secrets.
fn cells() -> (U256, U256, U256) {
    let (_, l) = bounds(LATER_LEN);
    let lo = l.add(U256([1, 0, 0, 0])).0;
    let hi = N.sub(U256([1, 0, 0, 0])).0.half_mod_floor().sub(l).0;
    let range = hi.sub(lo).0.add(U256([1, 0, 0, 0])).0;
    let width = div_small(range, N_COMMIT as u64);
    let spread = width.sub(l).0.sub(l).0.sub(U256([1, 0, 0, 0])).0;
    (lo, width, spread)
}

fn div_small(v: U256, d: u64) -> U256 {
    let mut r = [0u64; 4];
    let mut rem: u128 = 0;
    for i in (0..4).rev() {
        let cur = (rem << 64) | v.0[i] as u128;
        r[i] = (cur / d as u128) as u64;
        rem = cur % d as u128;
    }
    U256(r)
}

fn mul_small(v: U256, m: u64) -> U256 {
    let mut r = [0u64; 4];
    let mut carry: u128 = 0;
    for i in 0..4 {
        let cur = v.0[i] as u128 * m as u128 + carry;
        r[i] = cur as u64;
        carry = cur >> 64;
    }
    U256(r)
}

fn derive_scalars(key: &[u8; 32]) -> Vec<U256> {
    let (lo, width, spread) = cells();
    // A secret order of the cells: Fisher–Yates, each pick by rejection on
    // one byte of a PRF output.
    let mut order: Vec<u64> = (0..N_COMMIT as u64).collect();
    for i in (1..N_COMMIT).rev() {
        let m = i as u32 + 1;
        let limit = 256 - 256 % m;
        let pick = (0..)
            .flat_map(|attempt| prf(key, "cell", i as u32, attempt))
            .find(|&b| (b as u32) < limit)
            .unwrap() as u32
            % m;
        order.swap(i, pick as usize);
    }
    // Each secret's place in its cell: rejection on 31 bytes (248 bits).
    let spread_bytes = spread.to_be();
    assert_eq!(spread_bytes[0], 0, "spread fits 248 bits");
    (0..N_COMMIT)
        .map(|j| {
            let offset = (0..)
                .map(|attempt| {
                    let out = prf(key, "scalar", j as u32, attempt);
                    let mut b = [0u8; 32];
                    b[1..].copy_from_slice(&out[..31]);
                    U256::from_be(&b)
                })
                .find(|v| *v < spread)
                .unwrap();
            lo.add(mul_small(width, order[j])).0.add(offset).0
        })
        .collect()
}

// ------------------------------------------------------------ digests

/// The BIP143 preimage of input `index` with `code` as scriptCode, SIGHASH_ALL.
fn preimage(tx: &Transaction, index: usize, amount: u64, code: &[u8]) -> Vec<u8> {
    let mut prevouts = Vec::new();
    let mut seqs = Vec::new();
    for i in &tx.input {
        prevouts.extend(serialize(&i.previous_output));
        seqs.extend(i.sequence.0.to_le_bytes());
    }
    let mut outs = Vec::new();
    for o in &tx.output {
        outs.extend(serialize(o));
    }
    let input = &tx.input[index];
    let mut p = Vec::with_capacity(160 + code.len());
    p.extend(tx.version.0.to_le_bytes());
    p.extend(sha256d::Hash::hash(&prevouts).to_byte_array());
    p.extend(sha256d::Hash::hash(&seqs).to_byte_array());
    p.extend(serialize(&input.previous_output));
    p.extend(serialize(&VarInt(code.len() as u64)));
    p.extend_from_slice(code);
    p.extend(amount.to_le_bytes());
    p.extend(input.sequence.0.to_le_bytes());
    p.extend(sha256d::Hash::hash(&outs).to_byte_array());
    p.extend(tx.lock_time.to_consensus_u32().to_le_bytes());
    p.extend(1u32.to_le_bytes());
    p
}

fn digest_of(pre: &[u8]) -> U256 {
    U256::from_be(&sha256d::Hash::hash(pre).to_byte_array()).reduce()
}

/// D_0..D_9 of the vault input (spec §3.1).
pub fn digests(lock_script: &[u8], tx: &Transaction, index: usize, amount: u64) -> [U256; POSITIONS + 1] {
    let mut d = [U256::ZERO; POSITIONS + 1];
    for (m, start) in Lock::code_starts().iter().enumerate() {
        d[m] = digest_of(&preimage(tx, index, amount, &lock_script[*start..]));
    }
    d
}

/// The digest the ordinary key signs, D_9: needs only the public key.
pub fn ordinary_digest(pubkey: &[u8; 33], tx: &Transaction, index: usize, amount: u64) -> [u8; 32] {
    let mut code = vec![OP_CHECKSIGVERIFY, OP_CHECKSIGVERIFY, 0x21];
    code.extend_from_slice(pubkey);
    code.push(OP_CHECKSIG);
    sha256d::Hash::hash(&preimage(tx, index, amount, &code)).to_byte_array()
}

/// Goldfish's part: the ordinary signature, DER + SIGHASH_ALL.
pub fn ordinary_sign(key: &SecretKey, tx: &Transaction, index: usize, amount: u64) -> Vec<u8> {
    let pubkey = PublicKey::from_secret_key(secp(), key).serialize();
    let msg = Message::from_digest(ordinary_digest(&pubkey, tx, index, amount));
    let mut sig = secp().sign_ecdsa(&msg, key).serialize_der().to_vec();
    sig.push(0x01);
    sig
}

// ------------------------------------------------------------ positions

/// The 158 signed secrets, sorted, for the lookup (spec §4.3).
struct Table {
    keys: Vec<U256>,
    who: Vec<(u8, bool)>, // (entry, e = −1)
}

impl Table {
    fn new(scalars: &[U256]) -> Table {
        let mut all: Vec<(U256, u8, bool)> = Vec::with_capacity(2 * scalars.len());
        for (j, &s) in scalars.iter().enumerate() {
            all.push((s, j as u8, false));
            all.push((s.neg_mod(), j as u8, true));
        }
        all.sort_by(|a, b| a.0.cmp(&b.0));
        Table { keys: all.iter().map(|x| x.0).collect(), who: all.iter().map(|x| (x.1, x.2)).collect() }
    }

    /// The one entry (and sign) that passes a position with challenge d, if
    /// any: t = d + v with a ≤ min(t, N − t) ≤ L.
    #[inline]
    fn find(&self, d: U256, a: U256, l: U256) -> Option<(u8, bool)> {
        let x = d.neg_mod();
        let n = self.keys.len();
        let i = self.keys.partition_point(|k| *k < x);
        for c in [i % n, (i + n - 1) % n] {
            let u = d.add_mod(self.keys[c]).low();
            if u >= a && u <= l {
                return Some(self.who[c]);
            }
        }
        None
    }
}

fn challenge(z1: U256, z0: U256) -> U256 {
    let diff = z0.sub_mod(z1);
    diff.add_mod(diff)
}

/// Pool depths of each position's entry and the pins' entries (spec §4.5).
fn picks(entries: &[u8; POSITIONS]) -> Option<([usize; POSITIONS], [u8; PINS])> {
    let mut pool: Vec<u8> = (0..N_COMMIT as u8).collect();
    let mut idx = [0usize; POSITIONS];
    let mut tags = [0u8; PINS];
    for (i, &e) in entries.iter().enumerate() {
        let d = pool.iter().position(|&x| x == e)?;
        pool.remove(d);
        idx[i] = d;
        if i < PINS {
            if d + i >= pool.len() || entries[i + 1..].contains(&pool[d + i]) {
                return None;
            }
            tags[i] = pool.remove(d + i);
        }
    }
    Some((idx, tags))
}

/// Orders of the released openings the script would accept when only the
/// pins' tags are shown (spec §4.6).
fn arrangements(gates: &[u8; POSITIONS], tags: &[u8; PINS]) -> u64 {
    fn bits(xs: &[u8]) -> u128 {
        xs.iter().fold(0u128, |a, &x| a | 1u128 << x)
    }
    fn go(used: u128, shown: u128, gates: u128, tags: u128, memo: &mut HashMap<(u128, u128), u64>) -> u64 {
        let i = used.count_ones() as usize;
        if i == PINS {
            return (1..=(POSITIONS - PINS) as u64).product();
        }
        if let Some(&v) = memo.get(&(used, shown)) {
            return v;
        }
        let gone = used | shown;
        let mut total = 0;
        for g in 0..N_COMMIT {
            if gates >> g & 1 == 0 || used >> g & 1 == 1 {
                continue;
            }
            let (mut at, mut skip) = (g + 1, i);
            while at < N_COMMIT && (gone >> at & 1 == 1 || skip > 0) {
                if gone >> at & 1 == 0 {
                    skip -= 1;
                }
                at += 1;
            }
            if at < N_COMMIT && tags >> at & 1 == 1 && shown >> at & 1 == 0 {
                total += go(used | 1 << g, shown | 1 << at, gates, tags, memo);
            }
        }
        memo.insert((used, shown), total);
        total
    }
    go(0, 0, bits(gates), bits(tags), &mut HashMap::new())
}

/// A finished search: the transaction with its nonce set, and every witness
/// item but the ordinary signature (which is left empty).
#[derive(Clone, Debug)]
pub struct Found {
    pub tx: Transaction,
    pub witness: Vec<Vec<u8>>,
    pub tries: u64,
}

/// Every test of spec §4.4 on a transaction whose nonce is set; the witness
/// with an empty ordinary signature, or None.
fn assign(lock: &Lock, script: &[u8], secrets: &Secrets, table: &Table, tx: &Transaction, index: usize, amount: u64) -> Option<Vec<Vec<u8>>> {
    let z = digests(script, tx, index, amount);
    let lens = lock.lengths();
    let mut entries = [0u8; POSITIONS];
    let mut signs = [false; POSITIONS];
    for i in 0..POSITIONS {
        let (a, l) = bounds(lens[i]);
        let (e, neg) = table.find(challenge(z[i], z[i + 1]), a, l)?;
        if entries[..i].contains(&e) {
            return None;
        }
        entries[i] = e;
        signs[i] = neg;
    }
    let (idx, tags) = picks(&entries)?;
    if arrangements(&entries, &tags) > MAX_ARRANGEMENTS {
        return None;
    }
    let rinv = r_inv();
    let mut groups: Vec<Vec<Vec<u8>>> = Vec::new();
    for i in 0..POSITIONS {
        let (z1, z0) = (z[i], z[i + 1]);
        let s = secrets.scalars[entries[i] as usize];
        let es = if signs[i] { s.neg_mod() } else { s };
        let u = challenge(z1, z0).add_mod(es).low();
        let c = es.half_mod();
        let a = point(mul_mod(c.sub_mod(z1), rinv)?)?;
        let b = point(mul_mod(c.neg_mod().sub_mod(z0), rinv)?)?;
        let t = der_sig(r_value(), u);
        debug_assert_eq!(t.len(), lens[i] as usize);
        let mut g = Vec::new();
        if i < PINS {
            g.push(sha256::Hash::hash(&opening(secrets.scalars[tags[i] as usize])).to_byte_array().to_vec());
        }
        g.extend([t, a.to_vec(), opening(s), b.to_vec(), num_item(idx[i])]);
        groups.push(g);
    }
    let mut w = vec![vec![]];
    for g in groups.into_iter().rev() {
        w.extend(g);
    }
    w.push(script.to_vec());
    Some(w)
}

/// Try one nonce: set it on `tx` and run every test.
pub fn try_nonce(lock: &Lock, secrets: &Secrets, tx: &Transaction, index: usize, amount: u64, seq: u32, locktime: u32) -> Option<Found> {
    let mut tx = tx.clone();
    set_nonce(&mut tx, index, seq, locktime);
    let script = lock.script();
    let w = assign(lock, &script, secrets, &Table::new(&secrets.scalars), &tx, index, amount)?;
    Some(Found { tx, witness: w, tries: 1 })
}

fn set_nonce(tx: &mut Transaction, index: usize, seq: u32, locktime: u32) {
    tx.input[index].sequence = Sequence(SEQ_FLAG | seq);
    tx.lock_time = absolute::LockTime::from_consensus(locktime);
}

/// The nonce a found spend used: (seq, locktime).
pub fn nonce_of(tx: &Transaction, index: usize) -> (u32, u32) {
    (tx.input[index].sequence.0 & !SEQ_FLAG, tx.lock_time.to_consensus_u32())
}

// ------------------------------------------------------------ the search

type Block = GenericArray<u8, sha2::digest::consts::U64>;

const IV: [u32; 8] = [
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
];

/// One digest's preimage, hashed up to the block that holds the locktime.
#[derive(Clone)]
struct Mid {
    state: [u32; 8],
    tail: Vec<Block>,
    at: usize,
}

impl Mid {
    fn new(pre: &[u8]) -> Mid {
        let mut padded = pre.to_vec();
        padded.push(0x80);
        while padded.len() % 64 != 56 {
            padded.push(0);
        }
        padded.extend(((pre.len() as u64) * 8).to_be_bytes());
        let lt = pre.len() - 8;
        let cut = lt / 64 * 64;
        let mut state = IV;
        let head: Vec<Block> = padded[..cut].chunks(64).map(Block::clone_from_slice).collect();
        sha2::compress256(&mut state, &head);
        let tail = padded[cut..].chunks(64).map(Block::clone_from_slice).collect();
        Mid { state, tail, at: lt - cut }
    }

    /// SHA256d with this locktime, as a number mod N.
    #[inline]
    fn digest(&self, tail: &mut [Block], locktime: u32) -> U256 {
        let b = locktime.to_le_bytes();
        for (k, byte) in b.iter().enumerate() {
            let p = self.at + k;
            tail[p / 64][p % 64] = *byte;
        }
        let mut st = self.state;
        sha2::compress256(&mut st, tail);
        let mut outer = [0u8; 64];
        for (k, w) in st.iter().enumerate() {
            outer[4 * k..4 * k + 4].copy_from_slice(&w.to_be_bytes());
        }
        outer[32] = 0x80;
        outer[62] = 0x01; // 256 bits
        let mut st2 = IV;
        sha2::compress256(&mut st2, &[Block::clone_from_slice(&outer)]);
        let mut l = [0u64; 4];
        for i in 0..4 {
            l[3 - i] = (st2[2 * i] as u64) << 32 | st2[2 * i + 1] as u64;
        }
        U256(l).reduce()
    }
}

/// Live numbers of a running search.
#[derive(Default)]
pub struct Progress {
    pub tries: AtomicU64,
    pub stop: AtomicBool,
}

/// Expected tries of a lock at this first length (spec §4.6), for progress
/// and estimates: 2^31.79 at level 80.
pub fn expected_tries(first_len: u8) -> f64 {
    let w: f64 = [78., 75., 72., 69., 71., 70., 69., 68., 67.].iter().product();
    let p = |len: u8| {
        let b = (len as i32 - 28) as f64;
        // 4·(L − a + 1)/N
        4.0 * (2f64.powf(8.0 * b - 1.0) - 2f64.powf(8.0 * b - 9.0)) / 2f64.powi(256)
    };
    let mut theta = 0.952 * w * p(first_len);
    for _ in 1..POSITIONS {
        theta *= p(LATER_LEN);
    }
    1.0 / theta
}

const CHUNK: u64 = 2048;

/// Search the nonce of `tx` (whose vault input is `index`, worth `amount`)
/// on `threads` threads until a spend passes every test or `progress.stop`
/// is set. Outputs and other inputs are fixed before the search; they are
/// committed in every digest.
pub fn search(lock: &Lock, secrets: &Secrets, tx: &Transaction, index: usize, amount: u64, threads: usize, progress: &Progress) -> Option<Found> {
    let script = lock.script();
    let table = Table::new(&secrets.scalars);
    let starts = Lock::code_starts();
    let (a0, l0) = bounds(lock.first_len);
    let next = AtomicU64::new(0);
    let found: Mutex<Option<Found>> = Mutex::new(None);
    std::thread::scope(|scope| {
        for _ in 0..threads.max(1) {
            scope.spawn(|| {
                let mut job: Option<(u32, Mid, Mid, Transaction)> = None;
                let (mut t0, mut t1) = (Vec::new(), Vec::new());
                loop {
                    if progress.stop.load(Ordering::Relaxed) {
                        return;
                    }
                    let g = next.fetch_add(CHUNK, Ordering::Relaxed);
                    let seq = 1 + (g / LOCKTIME_COUNT) as u32;
                    if seq > SEQ_MAX {
                        return;
                    }
                    if job.as_ref().map(|j| j.0) != Some(seq) {
                        let mut t = tx.clone();
                        set_nonce(&mut t, index, seq, LOCKTIME_START);
                        let m0 = Mid::new(&preimage(&t, index, amount, &script[starts[0]..]));
                        let m1 = Mid::new(&preimage(&t, index, amount, &script[starts[1]..]));
                        t0 = m0.tail.clone();
                        t1 = m1.tail.clone();
                        job = Some((seq, m0, m1, t));
                    }
                    let (_, m0, m1, t) = job.as_ref().unwrap();
                    let first = LOCKTIME_START + (g % LOCKTIME_COUNT) as u32;
                    for lt in first..first + CHUNK as u32 {
                        let z1 = m0.digest(&mut t0, lt);
                        let z0 = m1.digest(&mut t1, lt);
                        if table.find(challenge(z1, z0), a0, l0).is_none() {
                            continue;
                        }
                        let mut cand = t.clone();
                        set_nonce(&mut cand, index, seq, lt);
                        if let Some(w) = assign(lock, &script, secrets, &table, &cand, index, amount) {
                            progress.stop.store(true, Ordering::Relaxed);
                            let tries = progress.tries.load(Ordering::Relaxed) + (lt - first + 1) as u64;
                            *found.lock().unwrap() = Some(Found { tx: cand, witness: w, tries });
                            return;
                        }
                    }
                    progress.tries.fetch_add(CHUNK, Ordering::Relaxed);
                }
            });
        }
    });
    found.into_inner().unwrap()
}

/// Put the ordinary signature in and the witness on the transaction.
pub fn finish(found: &Found, index: usize, ordinary_sig: Vec<u8>) -> Transaction {
    let mut w = found.witness.clone();
    w[0] = ordinary_sig;
    let mut tx = found.tx.clone();
    tx.input[index].witness = Witness::from_slice(&w);
    tx
}

// ------------------------------------------------------------ checking a spend

/// Check a vault spend the way the script would, plus the relay rules the
/// script doesn't (low-s, exact lengths), and that the release has at most
/// 120 arrangements. With `ordinary` false the ordinary signature may be
/// missing (Goldfish's view before it signs).
pub fn check_spend(lock: &Lock, tx: &Transaction, index: usize, amount: u64, ordinary: bool) -> Result<(), String> {
    let script = lock.script();
    let w: Vec<&[u8]> = tx.input[index].witness.iter().collect();
    if w.len() != WITNESS_ITEMS + 1 || w[WITNESS_ITEMS] != script.as_slice() {
        return Err("not this vault's witness".into());
    }
    if w[..WITNESS_ITEMS].iter().any(|x| x.len() > 80) {
        return Err("witness item over 80 bytes".into());
    }
    let z = digests(&script, tx, index, amount);
    let lens = lock.lengths();
    // Walk the groups from the top of the stack: position 0 first.
    let mut at = WITNESS_ITEMS;
    let mut pool: Vec<u8> = (0..N_COMMIT as u8).collect();
    let mut entries = [0u8; POSITIONS];
    let mut tags = [0u8; PINS];
    let verify = |sig: &[u8], key: &[u8], z: U256| -> Result<(), String> {
        let (ty, body) = sig.split_last().ok_or("empty signature")?;
        if *ty != 0x01 {
            return Err("signature not SIGHASH_ALL".into());
        }
        let s = Signature::from_der(body).map_err(|e| e.to_string())?;
        let k = PublicKey::from_slice(key).map_err(|e| e.to_string())?;
        if key.len() != 33 {
            return Err("key not compressed".into());
        }
        secp().verify_ecdsa(&Message::from_digest(z.to_be()), &s, &k).map_err(|_| "a signature check fails".to_string())
    };
    for i in 0..POSITIONS {
        let take = if i < PINS { 6 } else { 5 };
        let g = &w[at - take..at];
        at -= take;
        let (tag, rest) = if i < PINS { (Some(g[0]), &g[1..]) } else { (None, g) };
        let (t, a, sigma, b, idx) = (rest[0], rest[1], rest[2], rest[3], rest[4]);
        let d = match idx {
            [] => 0,
            [x] if *x > 0 && *x < 0x80 => *x as usize,
            _ => return Err("bad index".into()),
        };
        if d >= pool.len() {
            return Err("index past the pool".into());
        }
        let e = pool.remove(d);
        if hash160::Hash::hash(sigma).to_byte_array() != lock.commits[e as usize] {
            return Err("an opening doesn't match its commitment".into());
        }
        entries[i] = e;
        if let Some(tag) = tag {
            if d + i >= pool.len() {
                return Err("pin past the pool".into());
            }
            let p = pool.remove(d + i);
            if ripemd160::Hash::hash(tag).to_byte_array() != lock.commits[p as usize] {
                return Err("a pin's tag doesn't match".into());
            }
            tags[i] = p;
        }
        if t.len() != lens[i] as usize {
            return Err("short signature of the wrong length".into());
        }
        let (z1, z0) = (z[i], z[i + 1]);
        verify(sigma, a, z1)?;
        verify(t, b, z1)?;
        verify(sigma, b, z0)?;
        verify(t, a, z0)?;
    }
    if arrangements(&entries, &tags) > MAX_ARRANGEMENTS {
        return Err("too many arrangements".into());
    }
    if ordinary {
        verify(w[0], &lock.pubkey, z[POSITIONS])?;
    }
    Ok(())
}

/// Virtual size of a vault spend with every witness item at its largest,
/// for the fee, which is fixed before the search.
pub fn spend_vsize(lock: &Lock, tx: &Transaction, index: usize) -> u64 {
    let mut t = tx.clone();
    let mut w: Vec<Vec<u8>> = vec![vec![0; 73]];
    for i in (0..POSITIONS).rev() {
        if i < PINS {
            w.push(vec![0; 32]);
        }
        w.extend([vec![0; lock.lengths()[i] as usize], vec![0; 33], vec![0; 60], vec![0; 33], vec![0; 1]]);
    }
    w.push(vec![0; SCRIPT_LEN]);
    t.input[index].witness = Witness::from_slice(&w);
    t.vsize() as u64
}

#[cfg(test)]
mod tests {
    use super::*;
    use bdk_wallet::bitcoin::consensus::encode::deserialize;
    use bdk_wallet::bitcoin::hex::FromHex;
    use bdk_wallet::bitcoin::{transaction, Amount, OutPoint, ScriptBuf, TxIn, TxOut};

    fn tx_hex(s: &str) -> Transaction {
        deserialize(&Vec::<u8>::from_hex(s.trim()).unwrap()).unwrap()
    }

    fn mainnet() -> (Transaction, Transaction) {
        (
            tx_hex(include_str!("pqsb_vectors/pins-88-1-funding.hex")),
            tx_hex(include_str!("pqsb_vectors/pins-88-1-spend.hex")),
        )
    }

    fn hex32(s: &str) -> U256 {
        U256::from_be(&<[u8; 32]>::from_hex(s).unwrap())
    }

    #[test]
    fn constants() {
        let k = N.add(U256([1, 0, 0, 0])).0.half_mod_floor();
        let p = point(k).unwrap();
        assert_eq!(&p[1..12], &[0u8; 11]);
        assert_eq!(&p[12..], &R_BYTES);
        let one = mul_mod(r_value(), r_inv()).unwrap();
        assert_eq!(one, U256([1, 0, 0, 0]));
        assert_eq!(U256([3, 0, 0, 0]).half_mod().add_mod(U256([3, 0, 0, 0]).half_mod()), U256([3, 0, 0, 0]));
        let (lo, width, spread) = cells();
        assert_eq!(lo, U256::pow2(247));
        assert_eq!(width, hex32("019b8b577e613716aefcc26e2d5df984da4ba36c6590a9853d29d678ca3aac28"));
        assert_eq!(spread, hex32("009b8b577e613716aefcc26e2d5df984da4ba36c6590a9853d29d678ca3aac29"));
    }

    #[test]
    fn mainnet_spend() {
        let (funding, spend) = mainnet();
        let out = &funding.output[11];
        assert_eq!(spend.input[0].previous_output, OutPoint::new(funding.compute_txid(), 11));
        let amount = out.value.to_sat();
        assert_eq!(amount, 31_614);
        let w: Vec<&[u8]> = spend.input[0].witness.iter().collect();
        assert_eq!(w.len(), 51);
        let lock = Lock::parse(w[50]).unwrap();
        assert_eq!(lock.first_len, LEVEL_88);
        assert_eq!(lock.script(), w[50]);
        assert_eq!(lock.script_pubkey(), out.script_pubkey);

        let z = digests(w[50], &spend, 0, amount);
        assert_eq!(z[0], hex32("918fe898234a7814d1b3bac62dd31b1d2d4f3fefd62e47fb62006cedbea06973"));
        assert_eq!(z[9], hex32("7600b35ec4f19eb6794acdc3258c697c4c8a3934153a27bebe8e96df1d3689fa"));
        // Against the bitcoin crate's own BIP143 code.
        let mut cache = bdk_wallet::bitcoin::sighash::SighashCache::new(&spend);
        for (m, start) in Lock::code_starts().iter().enumerate() {
            let h = cache
                .p2wsh_signature_hash(0, bdk_wallet::bitcoin::Script::from_bytes(&w[50][*start..]), Amount::from_sat(amount), bdk_wallet::bitcoin::EcdsaSighashType::All)
                .unwrap();
            assert_eq!(z[m], U256::from_be(&h.to_byte_array()).reduce());
        }
        // The search's midstate path agrees.
        let m0 = Mid::new(&preimage(&spend, 0, amount, w[50]));
        let mut tail = m0.tail.clone();
        assert_eq!(m0.digest(&mut tail, spend.lock_time.to_consensus_u32()), z[0]);
        assert_eq!(nonce_of(&spend, 0), (1118, 873_553_473));

        check_spend(&lock, &spend, 0, amount, true).unwrap();
        let mut less = spend.clone();
        less.output[0].value = less.output[0].value - Amount::from_sat(1);
        assert!(check_spend(&lock, &less, 0, amount, true).is_err());
        assert!(spend_vsize(&lock, &spend, 0) >= spend.vsize() as u64);
        assert_eq!(spend.vsize(), 1060);
    }

    fn demo_root() -> Xpriv {
        use bdk_wallet::keys::bip39::Mnemonic;
        let m = Mnemonic::parse("happy gold fish swim round glass tank sign forget hello again satoshi").unwrap();
        Xpriv::new_master(bdk_wallet::bitcoin::Network::Signet, &m.to_seed("")).unwrap()
    }

    fn demo_spend(lock: &Lock) -> (Transaction, u64) {
        let amount = 100_000;
        let tx = Transaction {
            version: transaction::Version::TWO,
            lock_time: absolute::LockTime::ZERO,
            input: vec![TxIn { previous_output: OutPoint::new(sha256d::Hash::hash(b"funding").into(), 0), ..Default::default() }],
            output: vec![TxOut { value: Amount::from_sat(amount - 3_000), script_pubkey: ScriptBuf::new_p2wpkh(&bdk_wallet::bitcoin::WPubkeyHash::hash(&lock.pubkey)) }],
        };
        (tx, amount)
    }

    #[test]
    fn derivation_is_fixed() {
        let (lock, secrets, key) = derive(&demo_root(), 1, 0, LEVEL_80);
        secrets.check(&lock).unwrap();
        let again = derive(&demo_root(), 1, 0, LEVEL_80);
        assert_eq!(lock, again.0);
        assert_eq!(key, again.2);
        assert_ne!(lock, derive(&demo_root(), 1, 1, LEVEL_80).0);
        // Goldfish's derivation must give this script (shared vector).
        let h = sha256::Hash::hash(&lock.script());
        println!("demo seed, signet, vault 0, level 80: script sha256 {h}");
        assert_eq!(Lock::parse(&lock.script()).unwrap(), lock);
    }

    #[test]
    fn secrets_must_match() {
        let (lock, secrets, _) = derive(&demo_root(), 1, 0, LEVEL_80);
        let mut bad = secrets.clone();
        bad.scalars.swap(0, 1);
        assert!(bad.check(&lock).is_err());
    }

    fn threads() -> usize {
        std::env::var("PQSB_THREADS").ok().and_then(|v| v.parse().ok()).unwrap_or(2)
    }

    /// A whole spend of our own lock at the test length (every T 59 bytes,
    /// about 220 tries), signed last with the ordinary key.
    #[test]
    fn whole_spend_test_length() {
        whole_spend(LATER_LEN);
    }

    /// About 56,000 tries.
    #[test]
    fn whole_spend_58() {
        whole_spend(58);
    }

    /// The real thing, minutes of CPU: `PQSB_THREADS=6 nice -n 19 cargo test
    /// --release pqsb::tests::whole_spend_level_80 -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn whole_spend_level_80() {
        whole_spend(LEVEL_80);
    }

    fn whole_spend(first_len: u8) {
        let (lock, secrets, key) = derive(&demo_root(), 1, 7, first_len);
        let (tx, amount) = demo_spend(&lock);
        let start = std::time::Instant::now();
        let found = search(&lock, &secrets, &tx, 0, amount, threads(), &Progress::default()).expect("found");
        println!(
            "length {first_len}: {} tries ({:.2} of expected) in {:.1} s, nonce {:?}",
            found.tries,
            found.tries as f64 / expected_tries(first_len),
            start.elapsed().as_secs_f64(),
            nonce_of(&found.tx, 0)
        );
        assert!(check_spend(&lock, &tx_with(&found), 0, amount, false).is_ok());
        let sig = ordinary_sign(&key, &found.tx, 0, amount);
        let spend = finish(&found, 0, sig);
        check_spend(&lock, &spend, 0, amount, true).unwrap();
        let (seq, lt) = nonce_of(&spend, 0);
        let again = try_nonce(&lock, &secrets, &tx, 0, amount, seq, lt).unwrap();
        assert_eq!(again.witness, found.witness);
        assert!(spend.vsize() as u64 <= spend_vsize(&lock, &tx, 0));
        consensus_ok(&lock, &spend, amount);
    }

    fn tx_with(found: &Found) -> Transaction {
        finish(found, 0, vec![])
    }

    fn consensus_ok(lock: &Lock, spend: &Transaction, amount: u64) {
        let spk = lock.script_pubkey();
        let raw = serialize(spend);
        bitcoinconsensus::verify(spk.as_bytes(), amount, &raw, 0).expect("Bitcoin Core accepts the spend");
        let mut less = spend.clone();
        less.output[0].value = less.output[0].value - Amount::from_sat(1);
        assert!(bitcoinconsensus::verify(spk.as_bytes(), amount, &serialize(&less), 0).is_err());
    }

    #[test]
    fn mainnet_spend_consensus() {
        let (funding, spend) = mainnet();
        let out = &funding.output[11];
        bitcoinconsensus::verify(out.script_pubkey.as_bytes(), out.value.to_sat(), &serialize(&spend), 0).unwrap();
    }

    /// Search rate on this machine: `cargo test --release pqsb::tests::rate -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn rate() {
        let (lock, secrets, _) = derive(&demo_root(), 1, 0, LEVEL_80);
        let (tx, amount) = demo_spend(&lock);
        let threads = threads();
        let progress = Progress::default();
        let start = std::time::Instant::now();
        std::thread::scope(|s| {
            s.spawn(|| {
                std::thread::sleep(std::time::Duration::from_secs(10));
                progress.stop.store(true, Ordering::Relaxed);
            });
            let found = search(&lock, &secrets, &tx, 0, amount, threads, &progress);
            let secs = start.elapsed().as_secs_f64();
            let tries = progress.tries.load(Ordering::Relaxed) as f64;
            println!(
                "{threads} threads: {:.1} M tries/s; level 80 expects {:.0} s; found early: {}",
                tries / secs / 1e6,
                expected_tries(LEVEL_80) / (tries / secs),
                found.is_some()
            );
        });
    }
}
