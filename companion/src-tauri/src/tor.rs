//! Tor built in, with arti (the Tor Project's Tor in Rust): nothing to
//! install. It starts on first use and runs until Dove quits, behind a
//! proxy on a random localhost port that the p2p node and the Electrum
//! client use like any other SOCKS5 proxy (proxy setting `tor`), and the
//! firmware download like an HTTP proxy (it answers CONNECT too).

use std::net::{IpAddr, SocketAddr};
use std::path::PathBuf;
use std::sync::{mpsc, Mutex, OnceLock};
use std::time::Duration;

use arti_client::{config::TorClientConfigBuilder, DangerouslyIntoTorAddr, IntoTorAddr, StreamPrefs, TorAddr, TorClient};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};

use crate::Res;

/// Where arti keeps its state and its copy of the network's directory, so
/// later starts are quicker. Set once at startup.
static DIR: OnceLock<PathBuf> = OnceLock::new();
/// Off, starting (the bootstrap's answer still to come), or up at a port.
/// A start that outlasts one caller's wait stays here for the next caller,
/// so there's only ever one arti on the state folder.
enum State {
    Off,
    Starting(mpsc::Receiver<Res<SocketAddr>>),
    Up(SocketAddr),
}
static STATE: Mutex<State> = Mutex::new(State::Off);
/// The running Tor and its runtime, for lookups that want every address a
/// name has ([`resolve_all`]): SOCKS gives back only one.
static CLIENT: Mutex<Option<(std::sync::Arc<TorClient<tor_rtcompat::PreferredRuntime>>, tokio::runtime::Handle)>> = Mutex::new(None);

const BOOTSTRAP_TIMEOUT: Duration = Duration::from_secs(120);

/// Whether `addr` is the running built-in Tor's SOCKS5 port.
pub fn is_builtin(addr: SocketAddr) -> bool {
    matches!(*STATE.lock().unwrap(), State::Up(a) if a == addr)
}

pub fn set_dir(dir: PathBuf) {
    let _ = DIR.set(dir);
}

/// The local SOCKS5 address of the built-in Tor, starting it if it isn't
/// running yet (that takes a few seconds, longer the first time).
pub fn proxy() -> Res<SocketAddr> {
    let mut state = STATE.lock().unwrap();
    if let State::Up(addr) = *state {
        return Ok(addr);
    }
    if let State::Off = *state {
        let dir = DIR.get().cloned().ok_or("Tor: no folder for its state")?;
        let (tx, rx) = mpsc::channel::<Res<SocketAddr>>();
        std::thread::Builder::new()
            .name("tor".into())
            .spawn(move || {
                let rt = match tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build() {
                    Ok(rt) => rt,
                    Err(e) => return drop(tx.send(Err(e.to_string()))),
                };
                rt.block_on(serve(dir, tx));
            })
            .map_err(|e| e.to_string())?;
        *state = State::Starting(rx);
    }
    let State::Starting(rx) = &*state else { unreachable!() };
    match rx.recv_timeout(BOOTSTRAP_TIMEOUT) {
        Ok(Ok(addr)) => {
            *state = State::Up(addr);
            Ok(addr)
        }
        // arti gave up and its thread ended, so a later call can try again
        Ok(Err(e)) => {
            *state = State::Off;
            Err(e)
        }
        Err(mpsc::RecvTimeoutError::Timeout) => Err("Tor didn't connect in time. Try again in a minute.".into()),
        Err(mpsc::RecvTimeoutError::Disconnected) => {
            *state = State::Off;
            Err("Tor stopped".into())
        }
    }
}

/// Every address of each of `names`, looked up at once through the
/// built-in Tor if it's running (else none), each over a circuit of its own;
/// what has come back after `wait`. For the p2p node's DNS seeds: one
/// lookup at a time, through SOCKS, gives one address a name and can take
/// longer than all of these together.
pub fn resolve_all(names: &[String], wait: Duration) -> Vec<IpAddr> {
    let Some((tor, rt)) = CLIENT.lock().unwrap().clone() else { return vec![] };
    let (tx, rx) = mpsc::channel();
    for name in names {
        let (tor, tx, name) = (tor.clone(), tx.clone(), name.clone());
        rt.spawn(async move {
            let mut prefs = StreamPrefs::new();
            prefs.isolate_every_stream();
            if let Ok(Ok(ips)) = tokio::time::timeout(wait, tor.resolve_with_prefs(&name, &prefs)).await {
                let _ = tx.send(ips);
            }
        });
    }
    drop(tx);
    let deadline = std::time::Instant::now() + wait;
    let mut all = vec![];
    while let Ok(ips) = rx.recv_timeout(deadline.saturating_duration_since(std::time::Instant::now())) {
        all.extend(ips);
    }
    all
}

async fn serve(dir: PathBuf, ready: mpsc::Sender<Res<SocketAddr>>) {
    let config = match TorClientConfigBuilder::from_directories(dir.join("state"), dir.join("cache")).build() {
        Ok(c) => c,
        Err(e) => return drop(ready.send(Err(format!("Tor: {e}")))),
    };
    let tor = match TorClient::create_bootstrapped(config).await {
        Ok(t) => t,
        Err(e) => return drop(ready.send(Err(format!("Tor: {e}")))),
    };
    let listener = match TcpListener::bind("127.0.0.1:0").await {
        Ok(l) => l,
        Err(e) => return drop(ready.send(Err(e.to_string()))),
    };
    *CLIENT.lock().unwrap() = Some((tor.clone(), tokio::runtime::Handle::current()));
    let _ = ready.send(listener.local_addr().map_err(|e| e.to_string()));
    while let Ok((stream, _)) = listener.accept().await {
        let tor = tor.clone();
        tokio::spawn(async move {
            // a SOCKS5 greeting starts with its version, 5; HTTP with "CONNECT"
            let mut first = [0u8; 1];
            let served = match stream.peek(&mut first).await {
                Ok(1) if first[0] == b'C' => http_connect(stream, &tor).await,
                Ok(_) => socks5(stream, &tor).await,
                Err(e) => Err(e.to_string()),
            };
            if let Err(e) = served {
                eprintln!("tor: {e}");
            }
        });
    }
}

/// Just enough SOCKS5 (RFC 1928) for our own clients: no authentication,
/// CONNECT, and Tor's RESOLVE (0xF0), which the p2p node uses to look up its
/// DNS seeds through Tor. Every connection and lookup gets a circuit of its
/// own ([`isolated`]), so each peer is reached through its own exit (most
/// likely another one): one exit can't feed all of the node's peers the
/// same lie, or see all of a sync's traffic, and the peer we send to and
/// the one we hear it back from don't share one.
async fn socks5(mut s: TcpStream, tor: &TorClient<tor_rtcompat::PreferredRuntime>) -> Res<()> {
    let e = |e: std::io::Error| e.to_string();
    let prefs = isolated();
    let mut head = [0u8; 2];
    s.read_exact(&mut head).await.map_err(e)?;
    let mut methods = vec![0u8; head[1] as usize];
    s.read_exact(&mut methods).await.map_err(e)?;
    if head[0] != 5 || !methods.contains(&0) {
        s.write_all(&[5, 0xff]).await.map_err(e)?;
        return Err("SOCKS: no supported method".into());
    }
    s.write_all(&[5, 0]).await.map_err(e)?;
    let mut req = [0u8; 4];
    s.read_exact(&mut req).await.map_err(e)?;
    if req[0] == 5 && req[1] == 0xF0 && req[3] == 3 {
        let len = s.read_u8().await.map_err(e)? as usize;
        let mut name = vec![0u8; len];
        s.read_exact(&mut name).await.map_err(e)?;
        let _port = s.read_u16().await.map_err(e)?;
        let name = String::from_utf8(name).map_err(|_| "SOCKS: bad host name".to_string())?;
        let ips = tor.resolve_with_prefs(&name, &prefs).await.map_err(|e| e.to_string());
        let reply = match ips.as_deref() {
            Ok([IpAddr::V4(ip), ..]) => [&[5, 0, 0, 1][..], &ip.octets(), &[0, 0]].concat(),
            Ok([IpAddr::V6(ip), ..]) => [&[5, 0, 0, 4][..], &ip.octets(), &[0, 0]].concat(),
            _ => vec![5, 4, 0, 1, 0, 0, 0, 0, 0, 0],
        };
        s.write_all(&reply).await.map_err(e)?;
        return ips.map(|_| ());
    }
    if req[0] != 5 || req[1] != 1 {
        s.write_all(&[5, 7, 0, 1, 0, 0, 0, 0, 0, 0]).await.map_err(e)?;
        return Err("SOCKS: only CONNECT".into());
    }
    let target: Res<TorAddr> = match req[3] {
        1 | 4 => {
            let mut ip = vec![0u8; if req[3] == 1 { 4 } else { 16 }];
            s.read_exact(&mut ip).await.map_err(e)?;
            let port = s.read_u16().await.map_err(e)?;
            let ip: IpAddr = if ip.len() == 4 {
                <[u8; 4]>::try_from(ip).unwrap().into()
            } else {
                <[u8; 16]>::try_from(ip).unwrap().into()
            };
            // a peer's address, not a name we looked up ourselves
            (ip, port).into_tor_addr_dangerously().map_err(|e| e.to_string())
        }
        3 => {
            let len = s.read_u8().await.map_err(e)? as usize;
            let mut name = vec![0u8; len];
            s.read_exact(&mut name).await.map_err(e)?;
            let port = s.read_u16().await.map_err(e)?;
            let name = String::from_utf8(name).map_err(|_| "SOCKS: bad host name".to_string())?;
            (name, port).into_tor_addr().map_err(|e| e.to_string())
        }
        _ => Err("SOCKS: unknown address type".into()),
    };
    let stream = match target {
        Ok(t) => open(tor, t).await,
        Err(err) => Err(err),
    };
    let mut stream = match stream {
        Ok(st) => st,
        Err(err) => {
            let _ = s.write_all(&[5, 4, 0, 1, 0, 0, 0, 0, 0, 0]).await; // host unreachable
            return Err(err);
        }
    };
    s.write_all(&[5, 0, 0, 1, 0, 0, 0, 0, 0, 0]).await.map_err(e)?;
    let _ = tokio::io::copy_bidirectional(&mut s, &mut stream).await;
    Ok(())
}

/// HTTP CONNECT, for clients that speak only HTTP proxies (minreq, for the
/// firmware download): the same Tor streams as [`socks5`], names resolved
/// at the exit.
async fn http_connect(mut s: TcpStream, tor: &TorClient<tor_rtcompat::PreferredRuntime>) -> Res<()> {
    let e = |e: std::io::Error| e.to_string();
    // byte by byte, so nothing past the request's head is read here
    let mut head = Vec::new();
    while !head.ends_with(b"\r\n\r\n") {
        if head.len() >= 4096 {
            return Err("HTTP proxy: request too long".into());
        }
        head.push(s.read_u8().await.map_err(e)?);
    }
    let target = connect_target(&String::from_utf8_lossy(&head)).and_then(|(host, port)| (host.as_str(), port).into_tor_addr().map_err(|e| e.to_string()));
    let stream = match target {
        Ok(t) => open(tor, t).await,
        Err(err) => Err(err),
    };
    let mut stream = match stream {
        Ok(st) => st,
        Err(err) => {
            let _ = s.write_all(b"HTTP/1.1 502 Bad Gateway\r\n\r\n").await;
            return Err(err);
        }
    };
    s.write_all(b"HTTP/1.1 200 Connection established\r\n\r\n").await.map_err(e)?;
    let _ = tokio::io::copy_bidirectional(&mut s, &mut stream).await;
    Ok(())
}

/// The host and port of an HTTP `CONNECT host:port HTTP/1.1` request.
fn connect_target(head: &str) -> Res<(String, u16)> {
    let mut words = head.lines().next().unwrap_or("").split(' ');
    let (Some("CONNECT"), Some(authority)) = (words.next(), words.next()) else {
        return Err("HTTP proxy: only CONNECT".into());
    };
    let (host, port) = authority.rsplit_once(':').ok_or("HTTP proxy: no port")?;
    let port = port.parse().map_err(|_| "HTTP proxy: bad port".to_string())?;
    Ok((host.trim_start_matches('[').trim_end_matches(']').to_string(), port))
}

/// Every stream on a circuit of its own, so each peer is reached through its
/// own exit (most likely another one): one exit can't feed both of the
/// node's peers the same lie, or see all of a sync's traffic, and the peer
/// we send to and the one we hear it back from don't share one.
fn isolated() -> StreamPrefs {
    let mut prefs = StreamPrefs::new();
    prefs.isolate_every_stream();
    prefs
}

async fn open(tor: &TorClient<tor_rtcompat::PreferredRuntime>, target: TorAddr) -> Res<arti_client::DataStream> {
    let stream = tor.connect_with_prefs(target, &isolated()).await.map_err(|e| e.to_string())?;
    // which circuit and exit, to see that each connection has its own
    if let Some(t) = stream.client_stream_ctrl().and_then(|c| tor_proto::client::stream::ClientStreamCtrl::tunnel(&**c)) {
        let exit = t.last_hop_info().ok().flatten().map(|h| h.to_string()).unwrap_or_default();
        eprintln!("tor: circuit {} exit {exit}", t.unique_id());
    }
    Ok(stream)
}

#[cfg(test)]
mod tests {
    use super::connect_target;

    #[test]
    fn reads_a_connect_request() {
        let t = |h: &str| connect_target(h);
        assert_eq!(t("CONNECT api.github.com:443 HTTP/1.1\r\nHost: api.github.com:443\r\n\r\n").unwrap(), ("api.github.com".into(), 443));
        assert_eq!(t("CONNECT [2001:db8::1]:443 HTTP/1.1\r\n\r\n").unwrap(), ("2001:db8::1".into(), 443));
        assert!(t("GET http://example.com/ HTTP/1.1\r\n\r\n").unwrap_err().contains("only CONNECT"));
        assert!(t("CONNECT example.com HTTP/1.1\r\n\r\n").is_err());
    }
}
