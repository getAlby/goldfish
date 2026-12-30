// Reads Goldfish's screen through this computer's or phone's camera, as a wallet app would: the
// key on Connect wallet, which it says is the demo seed's or not, and the signed transaction,
// whose animated QR code it puts together and whose signature it verifies. Loaded by index.html
// only once one of its two buttons is clicked, and nothing leaves the page. No dependencies but the QR reader (jsQR, which index.html loads with it).
//
// The transaction is the page's own (firmware/sim/samples/mainpsbt_happy_gold_fish_base64.png),
// so what it must be is known: TX, its one input's key PUBKEY (the demo seed's m/84'/0'/0'/0/0)
// and SIGHASH, the BIP143 digest that key signs. Goldfish's signed PSBT leaves out the coin's
// amount and script, which is why the digest is here and not worked out from what was scanned.
// KEYS are the demo seed's keys as Connect wallet shows them, for mainnet and for testnet.
// make_codes.py works all of these out again and fails if they differ from these lines.
(function (root) {
  'use strict';
  var TX = '02000000010d575e09cc0ffca46a23cb94c7bf2b5db656ce922fd6be9ae1c2351abff3ec360000000000fdffffff02983a00000000000017a9143fb6e95812e57bb4691f9a4a628862a61a4f769b878126000000000000160014c0cebcd6c3d3ca8c75dc5ec62ebe55330ef910e200000000';
  var PUBKEY = '02a9caa5515d8b1d5304ca1cba255a652e93b47bac2d01d544e0eb66a829b69b5d';
  var SIGHASH = '1fd79b045833ad1dda1fc965610bb41d06023b023b3e6c50829d25c1b6073e96';

  var KEYS = ['[963ee9d9/84h/0h/0h]xpub6C1WjWApwaacVGr7hhy5L7zgby13NX1UGA4bkg8m9nQPAFTB9KGhXznpA4rD5w33sB9RYpNVDtpqGghYWyegL5o8M8KnmMFTuocQLZSBpu5',
              '[963ee9d9/84h/1h/0h]tpubDCWrjaDGsL6UGAU2JXXF4hCKDCj9PnuApBRF1abbucHPXS3xfk5iBxT43sayquGNJsGH6CrVkJXApPPQb4J47Zp9qo2SaqWBrfXB8f4tU8j'];

  function hex(bytes) { return Array.prototype.map.call(bytes, function (b) { return (b < 16 ? '0' : '') + b.toString(16); }).join(''); }

  // ------------------------------------------------------------ SHA-256 and CRC32
  var K = [];
  (function () {
    for (var n = 2; K.length < 64; n++) {
      var prime = true;
      for (var d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
      if (prime) K.push(Math.floor((Math.cbrt(n) % 1) * 4294967296));
    }
  })();
  function sha256(msg) {
    var h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var len = msg.length, total = (len + 9 + 63) & ~63, m = new Uint8Array(total), w = new Int32Array(64);
    m.set(msg); m[len] = 0x80;
    new DataView(m.buffer).setUint32(total - 4, len * 8);
    function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }
    for (var o = 0; o < total; o += 64) {
      for (var i = 0; i < 16; i++) w[i] = (m[o + 4 * i] << 24) | (m[o + 4 * i + 1] << 16) | (m[o + 4 * i + 2] << 8) | m[o + 4 * i + 3];
      for (i = 16; i < 64; i++) {
        var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3), s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (i = 0; i < 64; i++) {
        var t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
        var t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h[0] = (h[0] + a) | 0; h[1] = (h[1] + b) | 0; h[2] = (h[2] + c) | 0; h[3] = (h[3] + d) | 0;
      h[4] = (h[4] + e) | 0; h[5] = (h[5] + f) | 0; h[6] = (h[6] + g) | 0; h[7] = (h[7] + hh) | 0;
    }
    var out = new Uint8Array(32), v = new DataView(out.buffer);
    for (i = 0; i < 8; i++) v.setUint32(4 * i, h[i] >>> 0);
    return out;
  }
  function crc32(d) {
    var c = 0xFFFFFFFF;
    for (var i = 0; i < d.length; i++) {
      c ^= d[i];
      for (var k = 0; k < 8; k++) c = (c >>> 1) ^ (0xEDB88320 & -(c & 1));
    }
    return ~c >>> 0;
  }

  // ------------------------------------------------------------ UR (the port of firmware/src/app/ur.cpp's decoder)
  // Minimal bytewords: each byte is the first and last letter of its word.
  var WORDS = 'ableacidalsoapexaquaarchatomauntawayaxisbackbaldbarnbeltbetabiasbluebodybragbrewbulbbuzzcalmcashcatschefcityclawcodecolacookcost' +
    'cruxcurlcuspcyandarkdatadaysdelidicedietdoordowndrawdropdrumdulldutyeacheasyechoedgeepicevenexamexiteyesfactfairfernfigsfilmfish' +
    'fizzflapflewfluxfoxyfreefrogfuelfundgalagamegeargemsgiftgirlglowgoodgraygrimgurugushgyrohalfhanghardhawkheathelphighhillholyhope' +
    'hornhutsicedideaidleinchinkyintoirisironitemjadejazzjoinjoltjowljudojugsjumpjunkjurykeepkenokeptkeyskickkilnkingkitekiwiknoblamb' +
    'lavalazyleaflegsliarlimplionlistlogoloudloveluaulucklungmainmanymathmazememomenumeowmildmintmissmonknailnavyneednewsnextnoonnote' +
    'numbobeyoboeomitonyxopenovalowlspaidpartpeckplaypluspoempoolposepuffpumapurrquadquizraceramprealredorichroadrockroofrubyruinruns' +
    'rustsafesagascarsetssilkskewslotsoapsolosongstubsurfswantacotasktaxitenttiedtimetinytoiltombtoystriptunatwinuglyundouniturgeuser' +
    'vastveryvetovialvibeviewvisavoidvowswallwandwarmwaspwavewaxywebswhatwhenwhizwolfworkyankyawnyellyogayurtzapszerozestzinczonezoom';
  var LUT = {};
  for (var b = 0; b < 256; b++) LUT[WORDS[4 * b] + WORDS[4 * b + 3]] = b;

  // Bytewords to bytes, with the CRC32 at their end checked and taken off; null if wrong.
  function bytewords(s) {
    if (s.length % 2 || s.length < 10) return null;
    var out = new Uint8Array(s.length / 2);
    for (var i = 0; i < out.length; i++) {
      var v = LUT[s.substr(2 * i, 2)];
      if (v === undefined) return null;
      out[i] = v;
    }
    var n = out.length - 4, body = out.subarray(0, n);
    var want = ((out[n] << 24) | (out[n + 1] << 16) | (out[n + 2] << 8) | out[n + 3]) >>> 0;
    return crc32(body) === want ? body : null;
  }

  // The head of one CBOR item at c.p: its major type and value.
  function cborHead(c) {
    if (c.p >= c.d.length) return null;
    var first = c.d[c.p++], ai = first & 31, n = ai < 24 ? 0 : ai === 24 ? 1 : ai === 25 ? 2 : ai === 26 ? 4 : -1;
    if (n < 0 || c.d.length - c.p < n) return null;
    var v = n ? 0 : ai;
    while (n--) v = v * 256 + c.d[c.p++];
    return { major: first >> 5, val: v };
  }

  // Xoshiro256**, seeded from sha256(seed), as in the bc-ur reference.
  var M64 = (1n << 64n) - 1n;
  function rotl(x, k) { return ((x << k) | (x >> (64n - k))) & M64; }
  function xoshiro(seed) {
    var h = sha256(seed), s = [0n, 0n, 0n, 0n];
    for (var i = 0; i < 32; i++) s[i >> 3] = (s[i >> 3] << 8n) | BigInt(h[i]);
    return function () {   // the next draw as a double in [0, 1]
      var r = (rotl((s[1] * 5n) & M64, 7n) * 9n) & M64, t = (s[1] << 17n) & M64;
      s[2] ^= s[0]; s[3] ^= s[1]; s[1] ^= s[2]; s[0] ^= s[3];
      s[2] ^= t;
      s[3] = rotl(s[3], 45n);
      return Number(r) / 18446744073709551616;
    };
  }

  // Which fragments the part with sequence number `seq` mixes together.
  function chooseFragments(seq, n, checksum) {
    if (seq <= n) return [seq - 1];
    var seed = new Uint8Array(8), v = new DataView(seed.buffer);
    v.setUint32(0, seq); v.setUint32(4, checksum);
    var next = xoshiro(seed);
    // degree: weighted 1/i, sampled with Vose's alias method
    var P = [], prob = [], alias = [], S = [], L = [], sum = 0, i;
    for (i = 0; i < n; i++) sum += 1 / (i + 1);
    for (i = 0; i < n; i++) { P[i] = (1 / (i + 1)) * n / sum; alias[i] = 0; }
    for (i = n - 1; i >= 0; i--) (P[i] < 1 ? S : L).push(i);
    while (S.length && L.length) {
      var a = S.pop(), g = L.pop();
      prob[a] = P[a];
      alias[a] = g;
      P[g] += P[a] - 1;
      (P[g] < 1 ? S : L).push(g);
    }
    while (L.length) prob[L.pop()] = 1;
    while (S.length) prob[S.pop()] = 1;
    var r1 = next(), r2 = next();
    i = Math.min(Math.floor(n * r1), n - 1);
    var degree = (r2 < prob[i] ? i : alias[i]) + 1;
    // shuffle the indexes, take the first `degree`
    var remaining = [], out = [];
    for (i = 0; i < n; i++) remaining.push(i);
    for (i = 0; i < degree; i++) {
      var at = Math.min(Math.floor(next() * remaining.length), remaining.length - 1);
      out.push(remaining.splice(at, 1)[0]);
    }
    return out;
  }

  // Collects the frames of an animated UR. add(text) answers with
  //   { state: 'other' }                            not a UR, or one that doesn't read
  //   { state: 'progress', found, total }           a part of a message still coming
  //   { state: 'done', type, bytes }                the message; for crypto-psbt, the PSBT
  function UrDecoder() {
    var m = null;   // the message being collected

    function xor(dst, src) { for (var i = 0; i < dst.length; i++) dst[i] ^= src[i]; }
    function addPure(idx, data) {
      if (m.have[idx]) return;
      m.have[idx] = data;
      m.found++;
    }
    // Take the fragments we know out of a mixed part; one left makes it that fragment.
    function reduce(part) {
      part.idx = part.idx.filter(function (i) {
        if (m.have[i]) xor(part.data, m.have[i]);
        return !m.have[i];
      });
      if (part.idx.length === 1) addPure(part.idx[0], part.data);
      return part.idx.length > 1;
    }
    function finish(type, message, checksum) {
      if (checksum !== null && crc32(message) !== checksum) return { state: 'other' };
      var c = { d: message, p: 0 }, head = cborHead(c);
      if (type !== 'crypto-psbt') return { state: 'done', type: type, bytes: message };
      if (!head || head.major !== 2 || head.val > message.length - c.p) return { state: 'other' };
      return { state: 'done', type: type, bytes: message.subarray(c.p, c.p + head.val) };
    }

    this.add = function (text) {
      var p = /^ur:([a-z0-9-]+)\/(?:(\d+)-(\d+)\/)?([a-z]+)$/.exec(String(text).toLowerCase());
      var body = p && bytewords(p[4]);
      if (!body) return { state: 'other' };
      if (!p[2]) return finish(p[1], body, null);

      var c = { d: body, p: 0 }, arr = cborHead(c), f = [cborHead(c), cborHead(c), cborHead(c), cborHead(c)], data = cborHead(c);
      if (!arr || arr.major !== 4 || arr.val !== 5 || !data || data.major !== 2 || data.val !== body.length - c.p ||
          f.some(function (x) { return !x || x.major !== 0; })) return { state: 'other' };
      var seq = f[0].val, seqLen = f[1].val, msgLen = f[2].val, checksum = f[3].val, fragLen = data.val;
      if (!seq || !msgLen || !fragLen || seqLen !== Math.ceil(msgLen / fragLen) || seqLen > 1024) return { state: 'other' };
      var id = [p[1], seqLen, msgLen, checksum, fragLen].join();
      if (!m || m.id !== id) m = { id: id, have: [], found: 0, mixed: [], seen: {} };   // a different message: start over

      if (!m.seen[seq]) {   // a camera reads the same frame many times
        m.seen[seq] = true;
        var part = { idx: chooseFragments(seq, seqLen, checksum), data: body.slice(c.p) };
        if (part.idx.length === 1) addPure(part.idx[0], part.data);
        else if (reduce(part)) m.mixed.push(part);
        for (var before = -1; before !== m.found;) {
          before = m.found;
          m.mixed = m.mixed.filter(reduce);
        }
      }
      if (m.found < seqLen) return { state: 'progress', found: m.found, total: seqLen };
      var message = new Uint8Array(seqLen * fragLen);
      m.have.forEach(function (d, i) { message.set(d, i * fragLen); });
      return finish(p[1], message.subarray(0, msgLen), checksum);
    };
  }

  // ------------------------------------------------------------ ECDSA over secp256k1, verifying only
  var P = (1n << 256n) - (1n << 32n) - 977n;
  var N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
  var G = [0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798n, 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8n];
  function mod(a, m) { a %= m; return a < 0n ? a + m : a; }
  function pow(b, e, m) { var r = 1n; for (b = mod(b, m); e > 0n; e >>= 1n, b = b * b % m) if (e & 1n) r = r * b % m; return r; }
  function inv(a, m) { return pow(a, m - 2n, m); }
  function add(a, b) {   // points as [x, y], null for the point at infinity
    if (!a) return b;
    if (!b) return a;
    var l;
    if (a[0] === b[0]) {
      if (mod(a[1] + b[1], P) === 0n) return null;
      l = 3n * a[0] * a[0] * inv(2n * a[1], P);
    } else l = (b[1] - a[1]) * inv(b[0] - a[0], P);
    var x = mod(l * l - a[0] - b[0], P);
    return [x, mod(l * (a[0] - x) - a[1], P)];
  }
  function mul(k, pt) { var r = null; for (; k > 0n; k >>= 1n, pt = add(pt, pt)) if (k & 1n) r = add(r, pt); return r; }
  function big(bytes) { return bytes.length ? BigInt('0x' + hex(bytes)) : 0n; }

  // Is `der` (a DER signature) the signature of the compressed key `pub` over `digest`?
  function ecdsaVerify(der, pub, digest) {
    // 30 len 02 rlen r 02 slen s
    if (der.length < 8 || der[0] !== 0x30 || der[1] !== der.length - 2 || der[2] !== 2) return false;
    var rl = der[3], sAt = 4 + rl;
    if (sAt + 2 > der.length || der[sAt] !== 2 || sAt + 2 + der[sAt + 1] !== der.length) return false;
    // strict DER, as bitcoin asks (BIP 66): a number isn't empty or negative, and has no zero byte it doesn't need
    function strict(n) { return n.length > 0 && !(n[0] & 0x80) && !(n.length > 1 && n[0] === 0 && !(n[1] & 0x80)); }
    if (!strict(der.subarray(4, sAt)) || !strict(der.subarray(sAt + 2))) return false;
    var r = big(der.subarray(4, sAt)), s = big(der.subarray(sAt + 2));
    if (r < 1n || r >= N || s < 1n || s >= N) return false;
    if (pub.length !== 33 || (pub[0] !== 2 && pub[0] !== 3)) return false;
    var x = big(pub.subarray(1)), y = pow(x * x * x + 7n, (P + 1n) / 4n, P);
    if (x >= P || y * y % P !== mod(x * x * x + 7n, P)) return false;
    if ((y & 1n) !== BigInt(pub[0] & 1)) y = P - y;
    var w = inv(s, N), pt = add(mul(big(digest) * w % N, G), mul(r * w % N, [x, y]));
    return !!pt && mod(pt[0], N) === r;
  }

  // ------------------------------------------------------------ the signed PSBT
  // 'ok': this page's transaction, signed by the demo seed. 'different': a PSBT of another
  // transaction. 'unsigned': this transaction without a valid signature of that key. 'bad': no PSBT.
  function checkSigned(psbt) {
    var at = 5;
    if (hex(psbt.subarray(0, 5)) !== '70736274ff') return 'bad';
    function compact() {
      var v = psbt[at++];
      if (v < 0xfd) return v;
      var n = v === 0xfd ? 2 : v === 0xfe ? 4 : 8, out = 0;
      for (var i = 0; i < n; i++) out += psbt[at + i] * Math.pow(256, i);
      at += n;
      return out;
    }
    function map() {   // one key-value map, keys as hex
      var out = {};
      for (;;) {
        var klen = compact();
        if (klen === 0) return out;
        var key = hex(psbt.subarray(at, at + klen));
        at += klen;
        var vlen = compact();
        out[key] = psbt.subarray(at, at + vlen);
        at += vlen;
        if (!(at <= psbt.length)) throw new Error('cut short');
      }
    }
    try {
      var global = map();
      if (!global['00']) return 'bad';
      if (hex(global['00']) !== TX) return 'different';
      var sig = map()['02' + PUBKEY];   // the one input's partial signature for our key
      if (!sig || sig[sig.length - 1] !== 1) return 'unsigned';   // SIGHASH_ALL
      return ecdsaVerify(sig.subarray(0, sig.length - 1), unhex(PUBKEY), unhex(SIGHASH)) ? 'ok' : 'unsigned';
    } catch (e) {
      return 'bad';
    }
  }
  function unhex(s) { return new Uint8Array(s.match(/../g).map(function (h) { return parseInt(h, 16); })); }

  // ------------------------------------------------------------ the key
  // What Connect wallet shows, "[fingerprint/path]key": 'key-ok' for the demo seed's,
  // 'key-other' for another seed's (or a multisig key), null for anything else.
  function checkKey(text) {
    if (!/^\[[0-9a-f]{8}(\/[0-9]+h)+\][a-zA-Z0-9]+$/.test(text)) return null;
    return KEYS.indexOf(text) >= 0 ? 'key-ok' : 'key-other';
  }

  // ------------------------------------------------------------ the camera
  // Shows the camera in `video` and reads QR codes from it with `readQr` (jsQR) until it has
  // what `want` names: 'key', Connect wallet's key, or 'signed', a whole signed transaction.
  // say(state, found, total) reports: 'looking', 'progress', 'other' for a QR code that isn't
  // that (it keeps looking), then checkKey's or checkSigned's answer; or 'no-camera'.
  // Returns a function that turns the camera off.
  function watch(video, readQr, want, say) {
    var stream = null, stopped = false, timer = 0, dec = new UrDecoder();
    var canvas = document.createElement('canvas'), ctx = canvas.getContext('2d', { willReadFrequently: true });
    function stop() {
      stopped = true;
      clearTimeout(timer);
      if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
      video.srcObject = null;
    }
    function tick() {
      if (stopped) return;
      var w = video.videoWidth, h = video.videoHeight;
      if (w && h) {
        canvas.width = w; canvas.height = h;
        ctx.drawImage(video, 0, 0);
        var found = readQr(ctx.getImageData(0, 0, w, h).data, w, h);
        if (found && found.data) {
          var r = want === 'key' ? {} : dec.add(found.data), answer = null;
          if (want === 'key') answer = checkKey(found.data);
          else if (r.state === 'done' && r.type === 'crypto-psbt') answer = checkSigned(r.bytes);
          if (answer) { stop(); say(answer); return; }
          if (r.state === 'progress') say('progress', r.found, r.total);
          else say('other');
        }
      }
      timer = setTimeout(tick, 30);
    }
    // the back camera on a phone; the only one on most computers
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 }, height: { ideal: 720 } } }).then(function (s) {
      if (stopped) { s.getTracks().forEach(function (t) { t.stop(); }); return; }
      stream = s;
      video.srcObject = s;
      video.play();
      say('looking');
      tick();
    }, function () {
      if (stopped) return;   // stopped while the camera was still being asked for
      stop();
      say('no-camera');
    });
    return stop;
  }

  root.GoldfishCheck = { UrDecoder: UrDecoder, checkSigned: checkSigned, checkKey: checkKey, KEYS: KEYS, ecdsaVerify: ecdsaVerify, sha256: sha256, watch: watch, TX: TX, PUBKEY: PUBKEY, SIGHASH: SIGHASH };
})(typeof window !== 'undefined' ? window : module.exports);
