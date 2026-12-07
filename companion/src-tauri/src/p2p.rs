//! The wallet's chain data from Bitcoin's peer-to-peer network with compact
//! block filters (BIP157/158), through bdk_kyoto: no server learns which
//! addresses are the wallet's. Peers send a small filter per block; the
//! wallet checks them itself and fetches only whole blocks that match. Headers
//! are checked for proof of work, blocks against their headers, filters
//! against the filter-header chain.
//!
//! Each call runs a node for as long as it needs, then stops it: nothing
//! runs in the background and nothing is written to disk.
//!
//! Broadcasts ([`broadcast`]) go straight to the network over the built-in
//! Tor ([`crate::tor`]), whatever the wallet syncs from: not to a server,
//! which knows the wallet's addresses and would tie the transaction to them,
//! and not from this computer's IP.

use std::net::SocketAddr;
use std::time::Duration;

use bdk_kyoto::bip157::{self, chain::ChainState, tokio, Builder as NodeBuilder, Event, GossipMonitorRequestBuilder, Socks5Proxy};
use bdk_kyoto::builder::BuilderExt;
use bdk_kyoto::{state::Idle, wallets::Single};
use bdk_kyoto::{HashCheckpoint, LightClient, Requester, SyncConfig, TrustedPeer};
use bdk_wallet::bitcoin::{BlockHash, Network, Transaction, Txid};
use bdk_wallet::{Update, Wallet};

use crate::{err, FeeRates, Res};

/// A wallet's first sync scans filters from here: native segwit, so nothing
/// older on mainnet is ours.
fn anchor(network: Network) -> HashCheckpoint {
    match network {
        Network::Bitcoin => HashCheckpoint::segwit_activation(),
        n => HashCheckpoint::from_genesis(n),
    }
}

/// What a sync stopped on purpose returns.
pub const STOPPED: &str = "stopped";

/// Stop waiting on the network after this long.
const SYNC_TIMEOUT: Duration = Duration::from_secs(30 * 60);
const CALL_TIMEOUT: Duration = Duration::from_secs(3 * 60);

/// A broadcast goes out up to this many times, each waiting this long to
/// hear it back from the network.
const SEND_ROUNDS: usize = 3;
const ROUND: Duration = Duration::from_secs(60);

#[derive(Clone, Debug)]
pub struct P2p {
    network: Network,
    /// your own node, the only peer then; else peers from DNS seeds
    peer: Option<TrustedPeer>,
    proxy: Option<Socks5Proxy>,
    /// where the header chain starts for broadcasts and fee rates, from
    /// [`start_for`]: near the wallet's last synced block, so only a few
    /// headers are fetched
    pub start: Option<HashCheckpoint>,
}

/// A block a few below the wallet's tip, so a node started there has the
/// last blocks' headers for fee rates (a node knows no header at its start).
pub fn start_for(wallet: &Wallet) -> Option<HashCheckpoint> {
    let tip = wallet.latest_checkpoint();
    let cp = tip.iter().find(|cp| cp.height() + 4 <= tip.height())?;
    (cp.height() > 0).then(|| HashCheckpoint::new(cp.height(), cp.hash()))
}

impl P2p {
    /// `rest` is what follows `p2p://`: empty for peers found on the
    /// network, `host:port` for your own node. `proxy` is a SOCKS5 address
    /// (`socks5://127.0.0.1:9050` for Tor).
    pub fn new(network: Network, rest: &str, proxy: &str) -> Res<P2p> {
        let rest = rest.trim().trim_end_matches('/');
        let peer = if rest.is_empty() {
            None
        } else {
            let (host, port) = rest.rsplit_once(':').ok_or("your node needs a port, like p2p://192.168.1.10:8333")?;
            let port: u16 = port.parse().map_err(|_| "p2p: that port isn't a number")?;
            let host = host.trim_start_matches('[').trim_end_matches(']');
            Some(match host.parse::<std::net::IpAddr>() {
                Ok(ip) => TrustedPeer::from_socket_addr(SocketAddr::new(ip, port)),
                Err(_) => TrustedPeer::from_hostname(host, port),
            })
        };
        let proxy = match proxy.trim() {
            "" => None,
            p => {
                let addr = p.trim_start_matches("socks5h://").trim_start_matches("socks5://");
                let addr: SocketAddr = addr.parse().map_err(|_| "p2p takes a SOCKS5 proxy by IP, like socks5://127.0.0.1:9050 (Tor)")?;
                Some(Socks5Proxy::new(addr))
            }
        };
        Ok(P2p { network, peer, proxy, start: None })
    }

    fn node_builder(&self) -> NodeBuilder {
        let mut b = NodeBuilder::new(self.network).response_timeout(Duration::from_secs(10));
        if let Some(peer) = self.peer.clone() {
            b = b.add_peer(peer).whitelist_only().required_peers(1);
        } else {
            // more than one, so a peer hiding a filter is caught by the others
            b = b.required_peers(2);
        }
        if let Some(proxy) = self.proxy.clone() {
            b = b.socks5_proxy(proxy);
        }
        b
    }

    /// Set up a sync of `wallet` (cheap: hold the wallet's lock for this,
    /// not for [`P2p::run`]). A wallet that never synced scans from
    /// [`anchor`], or, when it's `new` (nothing ever paid to it), skips the
    /// scan and only follows the chain from now on. After that, from its
    /// last block. Also returns what the sync covers, for its progress.
    pub fn prepare(&self, wallet: &Wallet, new: bool) -> Res<(LightClient<Idle, Single>, Span)> {
        let builder = self.node_builder();
        let tip = wallet.latest_checkpoint().height();
        let client = match (tip, new) {
            (0, true) => builder.build_with_wallet(wallet, SyncConfig::new_wallet_sync().build()),
            (0, false) => builder.build_with_wallet(wallet, SyncConfig::wallet_recovery_sync(anchor(self.network)).build()),
            _ => builder.build_with_wallet(wallet, SyncConfig::sync_from_last_checkpoint().build()),
        };
        let start = if tip == 0 { anchor(self.network).height } else { tip };
        let span = Span {
            start,
            tip: tip_estimate(self.network).max(start),
            scans_blocks: !(tip == 0 && new),
            first: tip == 0 && !new,
            peers_needed: if self.peer.is_some() { 1 } else { 2 },
        };
        Ok((client.map_err(err)?, span))
    }

    /// Run a prepared sync to the chain's tip, telling `progress` how far
    /// it is. Setting `stop` ends it early with [`STOPPED`].
    pub fn run(
        client: LightClient<Idle, Single>,
        span: Span,
        progress: impl Fn(Progress) + Send + Sync + 'static,
        stop: std::sync::Arc<std::sync::atomic::AtomicBool>,
    ) -> Res<Update> {
        block_on(async move {
            let (client, logs, mut updates) = client.subscribe();
            tokio::spawn(log(logs.info_subscriber, logs.warning_subscriber, Some((span, Box::new(progress)))));
            let client = client.start();
            let stopped = async {
                while !stop.load(std::sync::atomic::Ordering::Relaxed) {
                    tokio::time::sleep(Duration::from_millis(300)).await;
                }
            };
            let update = tokio::select! {
                u = tokio::time::timeout(SYNC_TIMEOUT, updates.update()) => Some(u),
                _ = stopped => None,
            };
            let _ = client.requester().shutdown();
            update.ok_or(STOPPED.to_string())?.map_err(|_| "no answer from the network in time".to_string())?.map_err(err)
        })
    }

    /// A node that follows headers only, from `start`, until it's at the tip.
    async fn with_node<T, F, Fut>(&self, f: F) -> Res<T>
    where
        F: FnOnce(Requester, HashCheckpoint, Vec<BlockHash>) -> Fut,
        Fut: std::future::Future<Output = Res<T>>,
    {
        let start = self.start.unwrap_or_else(|| anchor(self.network));
        let (node, client) = self.node_builder().chain_state(ChainState::Checkpoint(start)).headers_only_sync().build();
        let bip157::Client { requester, info_rx, warn_rx, mut event_rx } = client;
        tokio::spawn(log(info_rx, warn_rx, None));
        let running = tokio::spawn(node.run());
        let synced = tokio::time::timeout(CALL_TIMEOUT, async {
            while let Some(event) = event_rx.recv().await {
                if let Event::FiltersSynced(s) = event {
                    return Some(s);
                }
            }
            None
        })
        .await;
        let result = match synced {
            Ok(Some(s)) => f(requester.clone(), s.tip(), s.recent_history().values().rev().map(|h| h.block_hash()).collect()).await,
            Ok(None) => Err("the node stopped: no peers".into()),
            Err(_) => Err("no answer from the network in time".into()),
        };
        let _ = requester.shutdown();
        let _ = running.await;
        result
    }

    /// Send to peers; done once one of them has asked for the transaction.
    pub fn broadcast(&self, tx: &Transaction) -> Res<Txid> {
        let tx = tx.clone();
        block_on(self.with_node(|r, _, _| async move {
            tokio::time::timeout(CALL_TIMEOUT, r.submit_package(tx.clone()))
                .await
                .map_err(|_| "no peer took the transaction in time".to_string())?
                .map_err(err)?;
            Ok(tx.compute_txid())
        }))
    }

    /// Rough rates from what the last three blocks paid on average (sat/vB).
    /// No mempool here, so this lags when fees move fast.
    pub fn fee_rates(&self) -> Res<FeeRates> {
        // before the first sync a node would fetch years of headers first
        if self.start.is_none() {
            return Err("no fee estimates before the first sync".into());
        }
        block_on(self.with_node(|r, _, recent| async move {
            let mut rates = Vec::new();
            for hash in recent.into_iter().take(3) {
                let rate = r.average_fee_rate(hash).await.map_err(err)?;
                rates.push(rate.to_sat_per_kwu() as f64 / 250.0);
            }
            if rates.is_empty() {
                return Err("no fee estimates".into());
            }
            rates.sort_by(|a, b| a.partial_cmp(b).unwrap());
            let round = |r: f64| (r.max(1.0) * 10.0).ceil() / 10.0;
            let (slow, normal, fast) = (rates[0], rates[rates.len() / 2], rates[rates.len() - 1]);
            Ok(FeeRates { fast: round(fast), normal: round(normal), slow: round(slow) })
        }))
    }
}

/// Where the node's header chain starts: the wallet's last synced block, so
/// it fetches only a few headers; a wallet that never synced starts from
/// the network's first block.
pub fn broadcast_start(wallet: &Wallet) -> HashCheckpoint {
    let tip = wallet.latest_checkpoint();
    if tip.height() > 0 {
        HashCheckpoint::new(tip.height(), tip.hash())
    } else {
        HashCheckpoint::from_genesis(wallet.network())
    }
}

/// Send `tx` to one random peer, and done once it comes back over a second
/// connection that hears what the network relays: so another peer took it,
/// not just the one we told (which may have dropped it, say for a fee below
/// its minimum). Until then it goes out again, to a random peer each time.
/// `proxy` is the built-in Tor's SOCKS5 address (every connection gets a
/// circuit of its own); start from [`broadcast_start`].
pub fn broadcast(network: Network, start: HashCheckpoint, proxy: Option<SocketAddr>, tx: &Transaction) -> Res<Txid> {
    let tx = tx.clone();
    // on a thread of its own: the node's runtime can't start inside the
    // caller's (Tauri runs commands on a tokio runtime)
    std::thread::spawn(move || send(network, start, proxy, tx)).join().map_err(|_| "the broadcast stopped unexpectedly".to_string())?
}

fn send(network: Network, start: HashCheckpoint, proxy: Option<SocketAddr>, tx: Transaction) -> Res<Txid> {
    let txid = tx.compute_txid();
    let rt = tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build().map_err(err)?;
    rt.block_on(async move {
        let mut b = NodeBuilder::new(network)
            .response_timeout(Duration::from_secs(10))
            .required_peers(2)
            .chain_state(ChainState::Checkpoint(start))
            .headers_only_sync();
        if let Some(proxy) = proxy {
            b = b.socks5_proxy(Socks5Proxy::new(proxy));
        }
        let (node, client) = b.build();
        let bip157::Client { requester: r, info_rx, warn_rx, event_rx: _events } = client;
        tokio::spawn(log(info_rx, warn_rx, None));
        let running = tokio::spawn(node.run());
        let result = async {
            let watch = GossipMonitorRequestBuilder::from_expected_inputs(tx.input.iter().map(|i| i.previous_output)).build();
            let mut heard = r.subscribe_to_gossip(watch).await.map_err(err)?.ok_or("already listening for transactions")?;
            let mut taken = false; // a peer asked for it at least once
            for _ in 0..SEND_ROUNDS {
                let round = async {
                    // queued until a peer is connected; a peer that already
                    // has it doesn't ask again, so this may never finish
                    let sent = r.submit_package(tx.clone());
                    tokio::pin!(sent);
                    let mut sending = true;
                    loop {
                        tokio::select! {
                            s = &mut sent, if sending => {
                                s.map_err(err)?;
                                sending = false;
                                taken = true;
                            }
                            t = heard.recv() => match t {
                                Some(t) if t.compute_txid() == txid => return Ok::<_, String>(()),
                                Some(_) => {}
                                None => return Err("the node stopped".to_string()),
                            },
                        }
                    }
                };
                if let Ok(done) = tokio::time::timeout(ROUND, round).await {
                    return done.map(|_| txid);
                }
            }
            Err(if taken {
                "A peer took it, but it hasn't spread yet. Try Broadcast again in a few minutes."
            } else {
                "No peer answered over Tor. Try Broadcast again in a few minutes."
            }
            .to_string())
        }
        .await;
        let _ = r.shutdown();
        let _ = running.await;
        result
    })
}

/// Run `f` on a runtime of its own, on a thread of its own: a runtime can't
/// start inside the caller's (Tauri runs commands on a tokio runtime).
fn block_on<T: Send>(f: impl std::future::Future<Output = Res<T>> + Send) -> Res<T> {
    std::thread::scope(|s| s.spawn(|| runtime()?.block_on(f)).join())
        .map_err(|_| "the node stopped unexpectedly".to_string())?
}

fn runtime() -> Res<tokio::runtime::Runtime> {
    tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build().map_err(err)
}

/// What a sync covers: from `start` to about `tip` (an estimate until the
/// headers arrive), and whether it checks blocks' filters for the wallet's
/// payments (not for a new wallet's first sync).
#[derive(Clone, Copy, Debug)]
pub struct Span {
    pub start: u32,
    pub tip: u32,
    pub scans_blocks: bool,
    /// the wallet's first sync, checking past blocks (later ones check only
    /// the blocks since the last)
    pub first: bool,
    pub peers_needed: u8,
}

/// Roughly the chain's height now, at one block per ten minutes from a
/// known block: only for progress before the headers say. Mainnet from the
/// 2024 halving (from its genesis it'd be 4% short); test networks from
/// their genesis, where testnet's bursts of blocks make it rougher.
fn tip_estimate(network: Network) -> u32 {
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs());
    let (height, time) = match network {
        Network::Bitcoin => (840_000, 1_713_571_767),
        n => (0, bdk_wallet::bitcoin::constants::genesis_block(n).header.time as u64),
    };
    height + (now.saturating_sub(time) / 600) as u32
}

/// How far a sync is. Its steps in order: `connecting` to peers, `headers`
/// (block headers), `filters` (the filters' own header chain), `checking`
/// (each block's filter for the wallet's payments; skipped for a new
/// wallet). `percent` is the step's, none when the chain turned out longer
/// than [`tip_estimate`] guessed (then `height` says how far it is);
/// `overall` the whole sync's, weighted by how long each step roughly takes,
/// for an estimate of the time left. `first`: the wallet's first sync.
#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq)]
pub struct Progress {
    pub step: &'static str,
    pub percent: Option<u8>,
    pub height: u32,
    pub first: bool,
    /// how many steps this sync has: 3 when it checks no blocks
    pub steps: u8,
    pub overall: u8,
    pub peers: u8,
    pub peers_needed: u8,
}

type OnProgress = Box<dyn Fn(Progress) + Send + Sync>;

/// Each step's share of a sync, in percent: checking blocks' filters, when
/// there is that step, takes far the longest.
fn weights(scans_blocks: bool) -> [u32; 3] {
    if scans_blocks {
        [10, 10, 80]
    } else {
        [50, 50, 0]
    }
}

async fn log(mut info: bip157::Receiver<bip157::Info>, mut warn: bip157::Receiver<bip157::Warning>, progress: Option<(Span, OnProgress)>) {
    let span = progress.as_ref().map(|(s, _)| *s);
    let (start, mut tip) = span.map_or((0, 0), |s| (s.start, s.tip));
    let weights = weights(span.is_some_and(|s| s.scans_blocks));
    // `top`: the highest header so far
    let (mut peers, mut step, mut top, mut last) = (0u8, 0usize, 0u32, None);
    let mut tell = |step: usize, h: u32, peers: u8, tip: u32| {
        let Some((span, f)) = &progress else { return };
        let pct = if step == 0 { 0 } else { (h.saturating_sub(start) as u64 * 100 / tip.saturating_sub(start).max(1) as u64).min(99) as u32 };
        let before: u32 = weights[..step.saturating_sub(1)].iter().sum();
        let overall = if step == 0 { 0 } else { before + weights[step - 1] * pct / 100 };
        // headers past the guessed tip: how far is unknown until they end
        let known = !(step == 1 && h >= tip);
        let p = Progress {
            step: ["connecting", "headers", "filters", "checking"][step],
            percent: known.then_some(pct as u8),
            height: h,
            first: span.first,
            steps: if span.scans_blocks { 4 } else { 3 },
            overall: overall.min(99) as u8,
            peers: peers.min(span.peers_needed),
            peers_needed: span.peers_needed,
        };
        if last != Some(p) {
            last = Some(p);
            f(p);
        }
    };
    tell(0, 0, 0, tip);
    loop {
        tokio::select! {
            i = info.recv() => match i {
                Some(bip157::Info::SuccessfulHandshake) if step == 0 => {
                    peers = peers.saturating_add(1);
                    tell(0, 0, peers, tip);
                }
                Some(bip157::Info::NewChainHeight(h)) => {
                    if h % 10_000 == 0 { eprintln!("p2p: headers at {h}"); }
                    top = top.max(h);
                    // new blocks also come in during the later steps
                    if step <= 1 {
                        (step, tip) = (1, tip.max(h));
                        tell(1, h, peers, tip);
                    } else {
                        tip = tip.max(h);
                    }
                }
                Some(bip157::Info::CFHeadersAdded(h)) if step <= 2 => {
                    if step < 2 {
                        // the headers are in: now the real tip, not the estimate
                        (step, tip) = (2, top.max(start));
                    }
                    tell(2, h, peers, tip);
                }
                Some(bip157::Info::FilterAdded(h)) => {
                    if h % 10_000 == 0 { eprintln!("p2p: filters at {h}"); }
                    if step < 3 {
                        (step, tip) = (3, top.max(start));
                    }
                    tell(3, h, peers, tip);
                }
                Some(i) => eprintln!("p2p: {i}"),
                None => break,
            },
            w = warn.recv() => match w {
                Some(w) => eprintln!("p2p warning: {w}"),
                None => break,
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Against signet's real peers: `cargo test p2p -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn p2p_syncs_signet() {
        let desc = "wpkh([9122d9e0/84'/1'/0']tpubDCYVtmaSaDzTxcgvoP5AHZNbZKZzrvoNH9KARep88vESc6MxRqAp4LmePc2eeGX6XUxBcdhAmkthWTDqygPz2wLAyHWisD299Lkdrj5egY6/<0;1>/*)";
        let mut w = Wallet::create_from_two_path_descriptor(desc.to_string()).network(Network::Signet).create_wallet_no_persist().unwrap();
        let mut p = P2p::new(Network::Signet, "", "").unwrap();
        let t = std::time::Instant::now();
        let update = { let (c, span) = p.prepare(&w, false).unwrap(); P2p::run(c, span, |_| {}, Default::default()).unwrap() };
        w.apply_update(update).unwrap();
        eprintln!(
            "synced in {:?}: tip {}, {} txs, balance {}",
            t.elapsed(),
            w.latest_checkpoint().height(),
            w.transactions().count(),
            w.balance().total()
        );
        // reopened from what settings.json would keep: syncs only new blocks
        let json = serde_json::to_vec(&w.take_staged().unwrap()).unwrap();
        eprintln!("saved state: {} KB", json.len() / 1024);
        let mut w = Wallet::load().load_wallet_no_persist(serde_json::from_slice(&json).unwrap()).unwrap().unwrap();
        let txs = w.transactions().count();
        let t = std::time::Instant::now();
        let update = { let (c, span) = p.prepare(&w, false).unwrap(); P2p::run(c, span, |_| {}, Default::default()).unwrap() };
        w.apply_update(update).unwrap();
        eprintln!("reopened and synced in {:?}", t.elapsed());
        assert!(w.transactions().count() >= txs);
        p.start = start_for(&w);
        eprintln!("fee node starts at {:?}", p.start);
        eprintln!("fees {:?}", p.fee_rates().unwrap());
    }

    /// Headers only, from a known signet block: `cargo test p2p -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn p2p_fee_rates_signet() {
        let mut p = P2p::new(Network::Signet, "", "").unwrap();
        p.start = Some(HashCheckpoint::try_from((194932, "0000014197afc2080256e22cb07ade59fbc1f9360a424ea97f55b38df43c7f08".to_string())).unwrap());
        let t = std::time::Instant::now();
        let fees = p.fee_rates().unwrap();
        eprintln!("fees {fees:?} in {:?}", t.elapsed());
        assert!(fees.slow <= fees.normal && fees.normal <= fees.fast);
    }

    /// The same over the built-in Tor: `cargo test p2p_over_tor -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn p2p_over_tor_signet() {
        let dir = std::env::temp_dir().join("dove-tor-test");
        crate::tor::set_dir(dir);
        let t = std::time::Instant::now();
        let proxy = crate::tor::proxy().unwrap();
        eprintln!("tor up at {proxy} in {:?}", t.elapsed());
        let mut p = P2p::new(Network::Signet, "", &format!("socks5://{proxy}")).unwrap();
        p.start = Some(HashCheckpoint::try_from((194932, "0000014197afc2080256e22cb07ade59fbc1f9360a424ea97f55b38df43c7f08".to_string())).unwrap());
        let t = std::time::Instant::now();
        let fees = p.fee_rates().unwrap();
        eprintln!("fees over tor {fees:?} in {:?}", t.elapsed());
    }

    /// A new wallet skips the scan: `cargo test p2p_new_wallet -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn p2p_new_wallet_signet() {
        let desc = "wpkh([9122d9e0/84'/1'/0']tpubDCYVtmaSaDzTxcgvoP5AHZNbZKZzrvoNH9KARep88vESc6MxRqAp4LmePc2eeGX6XUxBcdhAmkthWTDqygPz2wLAyHWisD299Lkdrj5egY6/<0;1>/*)";
        let mut w = Wallet::create_from_two_path_descriptor(desc.to_string()).network(Network::Signet).create_wallet_no_persist().unwrap();
        let p = P2p::new(Network::Signet, "", "").unwrap();
        let t = std::time::Instant::now();
        // a scan of past blocks, stopped ("this wallet is new")
        let stop = std::sync::Arc::new(std::sync::atomic::AtomicBool::new(false));
        let s = stop.clone();
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_secs(5));
            s.store(true, std::sync::atomic::Ordering::Relaxed);
        });
        let (c, span) = p.prepare(&w, false).unwrap();
        assert_eq!(P2p::run(c, span, |_| {}, stop).unwrap_err(), STOPPED);
        eprintln!("stopped after {:?}", t.elapsed());
        let (c, span) = p.prepare(&w, true).unwrap();
        let seen = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
        let s2 = seen.clone();
        w.apply_update(P2p::run(c, span, move |pr| s2.lock().unwrap().push(pr), Default::default()).unwrap()).unwrap();
        let seen = seen.lock().unwrap();
        eprintln!(
            "new wallet ready in {:?}: tip {}, {} txs, {} progress events, checking any: {}",
            t.elapsed(),
            w.latest_checkpoint().height(),
            w.transactions().count(),
            seen.len(),
            seen.iter().any(|p| p.step == "checking")
        );
        // this wallet has history, but a new wallet's past isn't scanned
        assert_eq!(w.transactions().count(), 0);
        assert!(w.latest_checkpoint().height() > 300_000);
    }

    /// The tip estimate for progress is past known blocks and not far off.
    #[test]
    fn tip_estimate_is_after_known_blocks() {
        let main = tip_estimate(Network::Bitcoin);
        assert!(main > 925_000 && main < 2_000_000, "{main}");
        assert!(tip_estimate(Network::Signet) > 194_932);
    }

    /// A recent signet block, so the node fetches only a few headers.
    fn signet_start() -> HashCheckpoint {
        HashCheckpoint::try_from((194932, "0000014197afc2080256e22cb07ade59fbc1f9360a424ea97f55b38df43c7f08".to_string())).unwrap()
    }

    /// Tauri runs commands on a tokio runtime; a broadcast from there must
    /// fail or succeed, not panic on starting its own. Regtest has no peers
    /// to find, so it ends in an error.
    #[test]
    fn broadcast_inside_a_runtime() {
        use bdk_wallet::bitcoin::{absolute::LockTime, transaction::Version};
        let tx = Transaction { version: Version::TWO, lock_time: LockTime::ZERO, input: vec![], output: vec![] };
        let rt = tokio::runtime::Builder::new_multi_thread().enable_all().build().unwrap();
        let r = rt.block_on(async { broadcast(Network::Regtest, HashCheckpoint::from_genesis(Network::Regtest), None, &tx) });
        assert!(r.is_err());
    }

    /// A transaction no peer accepts (it spends a coin that doesn't exist)
    /// is asked for but never relayed back, so the broadcast fails instead
    /// of claiming it went out, here over the built-in Tor:
    /// `cargo test p2p_broadcast_unrelayed -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn p2p_broadcast_unrelayed_signet() {
        use bdk_wallet::bitcoin::{absolute::LockTime, hashes::Hash, transaction::Version, Amount, OutPoint, ScriptBuf, TxIn, TxOut};
        let tx = Transaction {
            version: Version::TWO,
            lock_time: LockTime::ZERO,
            input: vec![TxIn { previous_output: OutPoint::new(Txid::from_byte_array([7; 32]), 0), ..Default::default() }],
            output: vec![TxOut { value: Amount::from_sat(10_000), script_pubkey: ScriptBuf::new_op_return([1u8; 8]) }],
        };
        crate::tor::set_dir(std::env::temp_dir().join("dove-tor-test"));
        let t = std::time::Instant::now();
        let proxy = crate::tor::proxy().unwrap();
        eprintln!("tor up at {proxy} in {:?}", t.elapsed());
        let t = std::time::Instant::now();
        let e = broadcast(Network::Signet, signet_start(), Some(proxy), &tx).unwrap_err();
        eprintln!("{e} after {:?}", t.elapsed());
        assert!(e.contains("hasn't spread") || e.contains("No peer answered"), "{e}");
    }
}
