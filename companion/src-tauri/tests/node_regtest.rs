//! Sync from your own pruned node over its RPC (`bitcoind://`), on regtest:
//! a full `bitcoind` (a peer, and the funder) and a pruned one (the
//! wallet's node). With `-blockfilterindex` the wallet's history, older
//! than the prune height, has its blocks from the peer; then the mempool, a
//! reorg, and a restart that picks up where the scan stopped. Without, the
//! history comes from the peer-to-peer sync and the mempool from the node.
//!
//! Needs `bitcoind` and `bitcoin-cli` on PATH; skipped (passes) without them.

use std::path::PathBuf;
use std::process::Command;
use std::time::{Duration, Instant};

use bdk_wallet::bitcoin::bip32::{DerivationPath, Xpriv, Xpub};
use bdk_wallet::bitcoin::secp256k1::Secp256k1;
use bdk_wallet::bitcoin::{Address, Network, NetworkKind};
use bdk_wallet::chain::Merge;
use bdk_wallet::{ChangeSet, KeychainKind, Wallet};
use companion::node::{self, Node, NodeScan, SyncTarget};
use companion::p2p::Progress;
use companion::{parse_key_export, Res};

struct Bitcoind {
    dir: PathBuf,
    rpc: u16,
}

impl Bitcoind {
    fn start(dir: PathBuf, p2p: u16, rpc: u16, extra: &[&str]) -> Bitcoind {
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let status = Command::new("bitcoind")
            .args(["-regtest", "-daemon", "-bind=127.0.0.1", "-rpcuser=u", "-rpcpassword=p", "-fallbackfee=0.0001"])
            .arg(format!("-datadir={}", dir.display()))
            .arg(format!("-port={p2p}"))
            .arg(format!("-rpcport={rpc}"))
            .args(extra)
            .status()
            .unwrap();
        assert!(status.success());
        let b = Bitcoind { dir, rpc };
        let until = Instant::now() + Duration::from_secs(60);
        while b.try_cli(&["getblockcount"]).is_err() {
            assert!(Instant::now() < until, "bitcoind didn't start");
            std::thread::sleep(Duration::from_millis(200));
        }
        b
    }

    fn try_cli(&self, args: &[&str]) -> Result<String, String> {
        let out = Command::new("bitcoin-cli")
            .args(["-regtest", "-rpcuser=u", "-rpcpassword=p"])
            .arg(format!("-rpcport={}", self.rpc))
            .args(args)
            .output()
            .unwrap();
        if out.status.success() {
            Ok(String::from_utf8(out.stdout).unwrap().trim().to_string())
        } else {
            Err(String::from_utf8_lossy(&out.stderr).to_string())
        }
    }

    fn cli(&self, args: &[&str]) -> String {
        self.try_cli(args).unwrap_or_else(|e| panic!("bitcoin-cli {args:?}: {e}"))
    }

    fn url(&self) -> String {
        format!("bitcoind://u:p@127.0.0.1:{}", self.rpc)
    }
}

impl Drop for Bitcoind {
    fn drop(&mut self) {
        let _ = self.try_cli(&["stop"]);
        std::thread::sleep(Duration::from_millis(500));
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

fn wait_for(what: &str, mut ok: impl FnMut() -> bool) {
    let until = Instant::now() + Duration::from_secs(60);
    while !ok() {
        assert!(Instant::now() < until, "timed out waiting for {what}");
        std::thread::sleep(Duration::from_millis(200));
    }
}

/// The app's side of a sync, without the app: the wallet, what it would
/// save, and the progress it was told.
struct Target {
    wallet: Wallet,
    chain: ChangeSet,
    node_scan: Option<NodeScan>,
    steps: Vec<Progress>,
    /// seen again (sent) once the sync reads the mempool
    resend: Option<bdk_wallet::bitcoin::Transaction>,
}

impl SyncTarget for Target {
    fn with(&mut self, f: &mut dyn FnMut(&mut Wallet, &mut Option<NodeScan>) -> Res<()>) -> Res<()> {
        f(&mut self.wallet, &mut self.node_scan)
    }
    fn save(&mut self) -> Res<()> {
        self.keep();
        Ok(())
    }
    fn progress(&mut self, p: Progress) {
        if p.step == "mempool" {
            if let Some(tx) = self.resend.take() {
                let now = std::time::UNIX_EPOCH.elapsed().unwrap().as_secs();
                self.wallet.apply_unconfirmed_txs([(tx, now)]);
            }
        }
        self.steps.push(p);
    }
    fn stop(&self) -> std::sync::Arc<std::sync::atomic::AtomicBool> {
        Default::default()
    }
}

impl Target {
    fn new(wallet: Wallet) -> Target {
        Target { wallet, chain: ChangeSet::default(), node_scan: None, steps: vec![], resend: None }
    }
    fn keep(&mut self) {
        if let Some(c) = self.wallet.take_staged() {
            self.chain.merge(c);
        }
    }
    /// progress reports of blocks fetched from other peers, after the first
    fn fetched(&self) -> usize {
        self.steps.iter().filter(|p| matches!(p.fetching, Some([got, _]) if got > 0)).count()
    }
    /// fetching the blocks that match is part of checking: the same step at
    /// the same percent as the checking just before
    fn fetching_is_checking(&self) -> bool {
        self.steps.windows(2).filter(|w| w[1].fetching.is_some()).all(|w| w[1].step == "checking" && w[1].overall == w[0].overall)
    }
    /// the highest block `step` reached
    fn top(&self, step: &str) -> Option<u32> {
        self.steps.iter().filter(|p| p.step == step).map(|p| p.height).max()
    }
}

/// Asked once: `bitcoind -version` writes `~/.bitcoin/settings.json`, so
/// tests asking at once can fail on each other's file.
fn have_bitcoind() -> bool {
    static HAVE: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *HAVE.get_or_init(|| Command::new("bitcoind").arg("-version").output().is_ok_and(|o| o.status.success()))
}

/// The watch-only key, as Goldfish's Connect wallet shows it on a test network.
fn test_account() -> companion::Account {
    let secp = Secp256k1::new();
    let seed = bdk_wallet::bip39::Mnemonic::parse("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")
        .unwrap()
        .to_seed("");
    let root = Xpriv::new_master(NetworkKind::Test, &seed).unwrap();
    let path: DerivationPath = "m/84h/1h/0h".parse().unwrap();
    let xpub = Xpub::from_priv(&secp, &root.derive_priv(&secp, &path).unwrap());
    parse_key_export(&format!("[{}/84h/1h/0h]{xpub}", root.fingerprint(&secp))).unwrap()
}

fn to(w: &Wallet, k: KeychainKind, i: u32) -> String {
    Address::from_script(&w.peek_address(k, i).script_pubkey(), Network::Regtest).unwrap().to_string()
}

fn mine(full: &Bitcoind, n: u32) {
    let a = full.cli(&["getnewaddress"]);
    full.cli(&["generatetoaddress", &n.to_string(), &a]);
}

fn caught_up(node: &Bitcoind, tip: &str) {
    wait_for("the node to catch up", || node.cli(&["getblockcount"]) == tip);
}

/// Old history with gaps: ext/150 is only found once ext/85 widens the
/// lookahead.
const GAPPED: [(KeychainKind, u32, &str); 5] = [
    (KeychainKind::External, 0, "0.1"),
    (KeychainKind::External, 30, "0.2"),
    (KeychainKind::Internal, 5, "0.3"),
    (KeychainKind::External, 85, "0.4"),
    (KeychainKind::External, 150, "0.5"),
];

/// `old` payments (older than what `pruned` keeps); then a recent one, in a
/// block the node still has. Returns that block's hash and the tip.
fn history(full: &Bitcoind, pruned: &Bitcoind, wallet: &Wallet, old: &[(KeychainKind, u32, &str)]) -> (String, String) {
    full.cli(&["createwallet", "funder"]);
    mine(full, 110);
    for &(k, i, btc) in old {
        full.cli(&["sendtoaddress", &to(wallet, k, i), btc]);
        mine(full, 1);
    }
    mine(full, 700);
    caught_up(pruned, &full.cli(&["getblockcount"]));
    pruned.cli(&["pruneblockchain", "600"]);
    let info: serde_json::Value = serde_json::from_str(&pruned.cli(&["getblockchaininfo"])).unwrap();
    assert!(info["pruneheight"].as_u64().unwrap() > 120, "{info}");

    full.cli(&["sendtoaddress", &to(wallet, KeychainKind::External, 2), "0.6"]);
    mine(full, 1);
    let recent = full.cli(&["getbestblockhash"]);
    let tip = full.cli(&["getblockcount"]);
    caught_up(pruned, &tip);
    (recent, tip)
}

fn wait_for_index(node: &Bitcoind, tip: &str) {
    wait_for("the filter index", || node.cli(&["getindexinfo"]).contains(&format!("\"best_block_height\": {tip}")));
}

/// Four ports nothing listens on now, for two nodes.
fn ports() -> [u16; 4] {
    let [a, b, c, d, ..] = ports_n::<6>();
    [a, b, c, d]
}

/// `N` ports nothing listens on now, all held until each is picked.
fn ports_n<const N: usize>() -> [u16; N] {
    let held: Vec<std::net::TcpListener> = (0..N).map(|_| std::net::TcpListener::bind("127.0.0.1:0").unwrap()).collect();
    std::array::from_fn(|i| held[i].local_addr().unwrap().port())
}

#[test]
fn a_pruned_node_finds_old_history() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1, p2, p3] = ports();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-listen=1"]);
    let peer = format!("127.0.0.1:{p0}");
    let pruned = Bitcoind::start(
        tmp.join("pruned"),
        p2,
        p3,
        &["-prune=1", "-fastprune", "-blockfilterindex=1", &format!("-connect={peer}")],
    );

    let account = test_account();
    let wallet = account.wallet().unwrap();
    let (recent, tip) = history(&full, &pruned, &wallet, &GAPPED);
    wait_for_index(&pruned, &tip);

    let mut node = Node::with_direct_peers(&pruned.url(), Network::Signet, vec![peer.clone()]).unwrap();
    assert!(node.fee_rates().unwrap().fast >= 0.1);
    assert!(node.describe().unwrap().starts_with("Your node is pruned and has a block filter index."));
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 210_000_000);
    assert_eq!(t.wallet.transactions().count(), 6);
    // five real ones, plus any filter false positive
    assert!(t.fetched() >= 5, "the old blocks came from the peer: {:?}", t.steps);
    assert!(t.steps.iter().filter(|p| p.fetching.is_some()).all(|p| p.step == "checking" && p.via == "pruned"));
    assert!(!t.steps.iter().any(|p| p.peer_filters), "filters from the index");
    assert!(t.fetching_is_checking(), "{:?}", t.steps);
    assert_eq!(t.wallet.derivation_index(KeychainKind::External), Some(150));
    let scan = t.node_scan.clone().unwrap();
    assert_eq!(scan.height.to_string(), tip);
    assert!(scan.scripts[0] >= 150 + node::GAP);

    // Unconfirmed: from the node's mempool.
    let txid = full.cli(&["sendtoaddress", &to(&t.wallet, KeychainKind::External, 3), "0.7"]);
    wait_for("the tx to reach the pruned node", || pruned.cli(&["getrawmempool"]).contains(&txid));
    node.sync(&mut t).unwrap();
    let b = t.wallet.balance();
    assert_eq!((b.confirmed.to_sat(), (b.trusted_pending + b.untrusted_pending).to_sat()), (210_000_000, 70_000_000));

    // A reorg puts an empty block in the recent one's place: its payment is
    // back in the mempool, pending again.
    pruned.cli(&["invalidateblock", &recent]);
    let elsewhere = to(&t.wallet, KeychainKind::External, 400);
    pruned.cli(&["generateblock", &elsewhere, "[]"]);
    wait_for_index(&pruned, &tip);
    node.sync(&mut t).unwrap();
    // The node may drop the 0.7 from its mempool (when it spends a coinbase
    // that is immature again one block lower): the wallet follows the node.
    let still = pruned.cli(&["getrawmempool"]).contains(&txid);
    let b = t.wallet.balance();
    let pending = 60_000_000 + if still { 70_000_000 } else { 0 };
    assert_eq!((b.confirmed.to_sat(), (b.trusted_pending + b.untrusted_pending).to_sat()), (150_000_000, pending));
    // and back to the other chain, now longer, with both payments in
    pruned.cli(&["reconsiderblock", &recent]);
    mine(&full, 1);
    let tip = full.cli(&["getblockcount"]);
    let best = full.cli(&["getbestblockhash"]);
    wait_for("the other chain", || pruned.cli(&["getbestblockhash"]) == best);
    wait_for_index(&pruned, &tip);
    node.sync(&mut t).unwrap();
    let b = t.wallet.balance();
    assert_eq!((b.confirmed.to_sat(), (b.trusted_pending + b.untrusted_pending).to_sat()), (280_000_000, 0));

    // A restart: the saved state, and only new blocks are tested.
    mine(&full, 3);
    let tip = full.cli(&["getblockcount"]);
    caught_up(&pruned, &tip);
    wait_for_index(&pruned, &tip);
    t.keep();
    let saved = serde_json::to_vec(&(&t.chain, &t.node_scan)).unwrap();
    let (chain, node_scan): (ChangeSet, Option<NodeScan>) = serde_json::from_slice(&saved).unwrap();
    let wallet = account.wallet_from(Some(chain.clone())).unwrap();
    let mut t = Target { wallet, chain, node_scan, steps: vec![], resend: None };
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 280_000_000);
    node.sync(&mut t).unwrap();
    let checked: Vec<_> = t.steps.iter().filter(|p| p.step == "checking").collect();
    assert_eq!(checked.len(), 1, "one batch, of the 3 new blocks: {:?}", t.steps);
    assert!(!checked[0].first);
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 280_000_000);

    // A wallet the user says is new skips the past blocks.
    let mut node = Node::with_direct_peers(&pruned.url(), Network::Signet, vec![peer]).unwrap();
    node.new_wallet = true;
    let mut t = Target::new(account.wallet().unwrap());
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 0);
    assert_eq!(t.node_scan.as_ref().unwrap().height.to_string(), tip);
    assert!(t.top("checking").is_none(), "{:?}", t.steps);
}

/// A pruned node without `-blockfilterindex`, like most: filters come from
/// other peers (here one that serves them, `-peerblockfilters`, standing in
/// for the network), blocks from the node, or from those peers where it
/// has pruned them; the mempool from the node.
/// A creation date moved earlier has the next sync check only the blocks
/// from it up to where the scan began; a later one checks nothing again,
/// and what was found stays.
#[test]
fn an_earlier_creation_date_checks_only_the_blocks_before() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-dates-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-blockfilterindex=1"]);
    let account = test_account();
    let wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 110);
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 0), "0.1"]);
    mine(&full, 20);
    let began: u32 = full.cli(&["getblockcount"]).parse::<u32>().unwrap() + 1;
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 1), "0.2"]);
    mine(&full, 5);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);

    let mut node = Node::connect(&full.url(), "", Network::Signet).unwrap();
    node.start = Some(began);
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 20_000_000);
    assert_eq!(t.node_scan.as_ref().unwrap().from, Some(began));

    // earlier: the older payment, from the blocks before only
    node.start = Some(100);
    t.steps.clear();
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 30_000_000);
    assert_eq!(t.node_scan.as_ref().unwrap().from, Some(100));
    assert!(t.top("checking").is_some_and(|h| h < began), "{:?}", t.top("checking"));

    // later: nothing checked again, both payments still there
    node.start = Some(began + 2);
    t.steps.clear();
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 30_000_000);
    assert_eq!(t.top("checking"), None);
}

#[test]
fn a_node_without_filters_syncs_from_peers() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1, p2, p3] = ports();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-bare-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-listen=1", "-blockfilterindex=1", "-peerblockfilters=1"]);
    let a = format!("127.0.0.1:{p0}");
    let bare = Bitcoind::start(tmp.join("bare"), p2, p3, &["-listen=1", "-prune=1", "-fastprune", &format!("-connect={a}")]);
    assert!(bare.cli(&["getindexinfo"]).trim() == "{\n}", "no index on this one");

    let mut account = test_account();
    account.network = Network::Regtest;
    let wallet = account.wallet().unwrap();
    // gaps the wallet's own lookahead covers
    let old = [(KeychainKind::External, 0, "0.1"), (KeychainKind::External, 20, "0.2"), (KeychainKind::Internal, 5, "0.3"), (KeychainKind::External, 40, "0.4")];
    let (_, tip) = history(&full, &bare, &wallet, &old);
    wait_for_index(&full, &tip);

    let mut node = Node::with_direct_peers(&bare.url(), Network::Signet, vec![a]).unwrap();
    assert!(node.filter_index_height().unwrap().is_none());
    let about = node.describe().unwrap();
    assert!(about.starts_with("Your node is pruned and has no block filter index.") && about.contains("Filters come from"), "{about}");
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 160_000_000);
    assert!(t.steps.iter().filter(|p| p.step == "checking").all(|p| p.via == "no_index_pruned" && p.peer_filters), "{:?}", t.steps);
    assert!(t.fetched() > 0, "the old blocks from the peer: {:?}", t.steps);
    assert!(t.fetching_is_checking(), "{:?}", t.steps);

    // unconfirmed: from the node's mempool
    let txid = full.cli(&["sendtoaddress", &to(&t.wallet, KeychainKind::External, 3), "0.7"]);
    wait_for("the tx to reach the pruned node", || bare.cli(&["getrawmempool"]).contains(&txid));
    node.sync(&mut t).unwrap();
    let b = t.wallet.balance();
    assert_eq!((b.confirmed.to_sat(), (b.trusted_pending + b.untrusted_pending).to_sat()), (160_000_000, 70_000_000));
}

/// `p2p://` with your own node: it's asked what it offers, gives the
/// headers, and the scan takes filters and blocks from it where it has
/// them, from other peers (here one full node, standing in for the
/// network) for the rest. Settings says which.
#[test]
fn a_p2p_node_is_asked_what_it_offers() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1, p2, p3, p4, p5] = ports_n::<6>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-p2p-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-listen=1", "-blockfilterindex=1", "-peerblockfilters=1"]);
    let other = format!("127.0.0.1:{p0}");
    let connect = format!("-connect={other}");
    let pruned = Bitcoind::start(tmp.join("pruned"), p2, p3, &["-listen=1", "-prune=1", "-fastprune", "-blockfilterindex=1", "-peerblockfilters=1", &connect]);
    let bare = Bitcoind::start(tmp.join("bare"), p4, p5, &["-listen=1", "-prune=1", "-fastprune", &connect]);

    let mut account = test_account();
    account.network = Network::Regtest;
    let old = [(KeychainKind::External, 0, "0.1"), (KeychainKind::External, 20, "0.2"), (KeychainKind::Internal, 5, "0.3"), (KeychainKind::External, 40, "0.4")];
    let (_, mut tip) = history(&full, &pruned, &account.wallet().unwrap(), &old);
    caught_up(&bare, &tip);
    bare.cli(&["pruneblockchain", "600"]);
    wait_for_index(&full, &tip);
    wait_for_index(&pruned, &tip);
    let own = |port: u16| companion::p2p::P2p::new(Network::Regtest, &format!("localhost:{port}"), "").unwrap().other_peers(vec![other.clone()]);

    for (port, via, about) in [
        (p0, "", "Your node shares block filters and keeps every block, so Dove syncs from it alone."),
        (p2, "pruned_node", "Your node is pruned: its filters are used along with other peers directly"),
        (p4, "no_filters", "Your node is pruned and doesn't share block filters"),
    ] {
        let p = own(port);
        let said = p.describe().unwrap().unwrap();
        assert!(said.starts_with(about), "{said}");
        let mut t = Target::new(account.wallet().unwrap());
        p.sync(&mut t, false).unwrap();
        assert_eq!(t.wallet.balance().confirmed.to_sat(), 160_000_000, "{via}");
        assert_eq!(t.node_scan.as_ref().unwrap().height.to_string(), tip, "{via}");
        assert!(t.top("headers").is_some(), "{via}: {:?}", t.steps);
        // the scan's steps say why other peers stand in, if they do
        assert!(t.steps.iter().filter(|p| p.step == "checking").all(|p| p.via == via), "{via}: {:?}", t.steps);
        // old blocks: from the other peer, unless your node keeps them all
        assert_eq!(t.fetched() > 0, !via.is_empty(), "{via}: {:?}", t.steps);

        // a restart: only the new blocks are tested
        t.keep();
        mine(&full, 3);
        tip = full.cli(&["getblockcount"]);
        caught_up(&pruned, &tip);
        caught_up(&bare, &tip);
        wait_for_index(&full, &tip);
        wait_for_index(&pruned, &tip);
        t.steps.clear();
        p.sync(&mut t, false).unwrap();
        assert_eq!(t.node_scan.as_ref().unwrap().height.to_string(), tip, "{via}");
        let checked: Vec<_> = t.steps.iter().filter(|p| p.step == "checking").collect();
        assert!(!checked.is_empty() && checked.iter().all(|p| !p.first), "{via}: {:?}", t.steps);
        assert_eq!(t.wallet.balance().confirmed.to_sat(), 160_000_000, "{via}");
    }

    // a new wallet: headers to the tip, no past blocks
    let mut t = Target::new(account.wallet().unwrap());
    own(p0).sync(&mut t, true).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 0);
    assert!(t.top("checking").is_none(), "{:?}", t.steps);

    // no own node: nothing to say; a node that isn't there: said
    assert!(companion::p2p::P2p::new(Network::Regtest, "", "").unwrap().describe().unwrap().is_none());
    let [gone, ..] = ports_n::<1>();
    let err = own(gone).describe().unwrap_err();
    assert!(err.starts_with("Can't reach your node at "), "{err}");
}

/// A `p2p://` sync resumes with the headers from near where the last one
/// ended. When the wallet then needs more scripts (addresses handed out
/// since), those are tested from where the wallet was, with the headers
/// fetched again from there: a payment to one of them in an older block is
/// found, not skipped.
#[test]
fn more_scripts_after_a_resumed_p2p_sync_are_tested_from_the_start() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-widen-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-listen=1", "-blockfilterindex=1", "-peerblockfilters=1"]);
    let mut account = test_account();
    account.network = Network::Regtest;
    let wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 110);
    // past the lookahead, in a block before the wallet's first payment
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 200), "0.5"]);
    mine(&full, 20);
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 0), "0.1"]);
    mine(&full, 10);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);

    let other = format!("127.0.0.1:{p0}");
    let p = companion::p2p::P2p::new(Network::Regtest, &format!("localhost:{p0}"), "").unwrap().other_peers(vec![other]);
    let mut t = Target::new(wallet);
    p.sync(&mut t, false).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 10_000_000);
    let first = t.node_scan.clone().unwrap();

    // addresses handed out past the end of what's covered
    t.keep();
    mine(&full, 10);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);
    t.wallet.reveal_addresses_to(KeychainKind::External, 120).for_each(drop);
    t.steps.clear();
    p.sync(&mut t, false).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 60_000_000, "{:?}", t.steps);
    let scan = t.node_scan.as_ref().unwrap();
    assert_eq!((scan.height.to_string(), scan.from), (tip, first.from));
    assert!(scan.scripts[0] > 200, "{scan:?}");
}

/// "This wallet is new" skips the past blocks for good: the next refresh
/// checks only new ones. A creation date set since checks them after all.
#[test]
fn skipped_history_stays_skipped() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-skip-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-blockfilterindex=1"]);
    let account = test_account();
    let wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 110);
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 0), "0.1"]);
    mine(&full, 5);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);

    let mut node = Node::connect(&full.url(), "", Network::Signet).unwrap();
    node.new_wallet = true;
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 0);

    // a refresh: only the new blocks
    node.new_wallet = false;
    mine(&full, 3);
    let tip: u32 = full.cli(&["getblockcount"]).parse().unwrap();
    wait_for_index(&full, &tip.to_string());
    t.steps.clear();
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 0);
    assert!(t.steps.iter().filter(|p| p.step == "checking").all(|p| p.height > tip - 3), "{:?}", t.steps);
    assert!(t.node_scan.as_ref().unwrap().skipped);

    // a creation date set since (Settings clears `skipped`): checked
    t.node_scan.as_mut().unwrap().skipped = false;
    node.start = Some(100);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 10_000_000);
}

/// Addresses aren't always paid in the order they were handed out: with
/// filters from your node, a later address paid in an earlier block than
/// the one that widened the scan is still found.
#[test]
fn a_later_address_paid_earlier_is_found() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-order-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-blockfilterindex=1"]);
    let account = test_account();
    let wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 110);
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 105), "0.5"]);
    mine(&full, 10);
    // the one that widens the scan, paid later
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 85), "0.1"]);
    mine(&full, 5);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);

    let mut node = Node::connect(&full.url(), "", Network::Signet).unwrap();
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 60_000_000);
}

/// Your node's chain going back (blocks invalidated, none mined on top yet)
/// takes the payments in them back to unconfirmed, and the scan back below.
#[test]
fn a_chain_that_went_back_unconfirms_its_payments() {
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-back-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-blockfilterindex=1"]);
    let account = test_account();
    let wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 110);
    full.cli(&["sendtoaddress", &to(&wallet, KeychainKind::External, 0), "0.1"]);
    mine(&full, 3);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);

    let mut node = Node::connect(&full.url(), "", Network::Signet).unwrap();
    let mut t = Target::new(wallet);
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 10_000_000);

    // the block with the payment, and those on it, invalidated
    full.cli(&["invalidateblock", &full.cli(&["getblockhash", "111"])]);
    caught_up(&full, "110");
    node.sync(&mut t).unwrap();
    let b = t.wallet.balance();
    assert_eq!((b.confirmed.to_sat(), (b.trusted_pending + b.untrusted_pending).to_sat()), (0, 10_000_000));
    assert!(t.wallet.latest_checkpoint().height() <= 110);
    assert!(t.node_scan.as_ref().unwrap().height <= 110);

    // mined again: confirmed again
    mine(&full, 1);
    let tip = full.cli(&["getbestblockhash"]);
    wait_for("the filter index", || full.try_cli(&["getblockfilter", &tip]).is_ok());
    node.sync(&mut t).unwrap();
    assert_eq!(t.wallet.balance().confirmed.to_sat(), 10_000_000);
}

/// A send the wallet sees again while the sync reads the mempool (sent
/// again from here) isn't taken for gone from it; one not seen since,
/// missing from the node's mempool, is.
#[test]
fn a_send_seen_during_the_sync_isnt_taken_for_gone() {
    use bdk_wallet::bitcoin::hashes::Hash;
    use bdk_wallet::bitcoin::{absolute, transaction, Amount, OutPoint, Transaction, TxIn, TxOut, Txid};
    if !have_bitcoind() {
        eprintln!("skipped: no bitcoind on PATH");
        return;
    }
    let [p0, p1] = ports_n::<2>();
    let tmp = std::env::temp_dir().join(format!("companion-regtest-evict-{}", std::process::id()));
    let full = Bitcoind::start(tmp.join("full"), p0, p1, &["-blockfilterindex=1"]);
    let account = test_account();
    let mut wallet = account.wallet().unwrap();
    full.cli(&["createwallet", "funder"]);
    mine(&full, 105);
    let tip = full.cli(&["getblockcount"]);
    wait_for_index(&full, &tip);
    // something in the node's mempool, so the sync reads it
    let other = full.cli(&["getnewaddress"]);
    full.cli(&["sendtoaddress", &other, "1"]);

    // one the node doesn't have, seen a while ago
    let tx = Transaction {
        version: transaction::Version::TWO,
        lock_time: absolute::LockTime::ZERO,
        input: vec![TxIn { previous_output: OutPoint::new(Txid::from_byte_array([7; 32]), 0), ..Default::default() }],
        output: vec![TxOut { value: Amount::from_sat(5_000), script_pubkey: wallet.peek_address(KeychainKind::External, 0).script_pubkey() }],
    };
    let txid = tx.compute_txid();
    let before = std::time::UNIX_EPOCH.elapsed().unwrap().as_secs() - 100;
    wallet.apply_unconfirmed_txs([(tx.clone(), before)]);
    let mut node = Node::connect(&full.url(), "", Network::Signet).unwrap();
    let mut t = Target::new(wallet);
    t.resend = Some(tx);
    node.sync(&mut t).unwrap();
    assert!(t.steps.iter().any(|p| p.step == "mempool"), "{:?}", t.steps);
    assert!(t.wallet.transactions().any(|c| c.tx_node.txid == txid), "kept: seen again during the sync");

    // a sync later, not seen since: gone
    std::thread::sleep(Duration::from_secs(2));
    node.sync(&mut t).unwrap();
    assert!(!t.wallet.transactions().any(|c| c.tx_node.txid == txid), "taken for gone");
}
