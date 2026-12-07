# Dove on Android

An early test build: arm64 only. Tried on one Android phone with a signet
wallet: it starts, scanning Goldfish's QR code with the phone's camera links
a wallet, and a p2p sync over the built-in Tor finishes (the screen stays on
while it syncs; with the screen off Android pauses it). Not tried yet:
sending, broadcasting, mainnet, multisig. Not for real funds.

Released through [Zapstore](https://zapstore.dev) with
[zsp](https://github.com/zapstore/zsp); the listing is `zapstore.yaml`.

## Build

Needs the Android SDK and NDK, JDK 17 (with `javac`) and the Rust target
(`rustup target add aarch64-linux-android`).

```bash
export ANDROID_HOME=~/Android/Sdk
export NDK_HOME=$ANDROID_HOME/ndk/27.1.12297006
export JAVA_HOME=/path/to/jdk-17   # any JDK 17 with javac
cd companion/src-tauri
cargo tauri android build --apk --target aarch64 --ci
```

The APK lands in
`gen/android/app/build/outputs/apk/universal/release/`:
`app-universal-release.apk` when signed (below), `app-universal-release-unsigned.apk`
otherwise. The version is `tauri.conf.json`'s; Android's version code is
derived from it (0.2.0 → 2000), and Zapstore takes only a higher one than the
last it published.

`gen/android` is what `cargo tauri android init` writes; it is ignored by
git (`src-tauri/.gitignore` has `gen/`), so the signing setup below and
`MainActivity.kt` live only in that checkout until they are committed.

### 16 KB pages

Android 15+ devices with 16 KB pages, and Google Play, need native libraries
aligned to 16 KB. NDK r28 and later do that by default; with r27,
`src-tauri/.cargo/config.toml` passes `-z max-page-size=16384` to the linker.
To check a build:

```bash
$ANDROID_HOME/build-tools/36.0.0/zipalign -c -P 16 -v 4 <apk> | grep -E 'libcompanion|Verification'
unzip -o -q <apk> lib/arm64-v8a/libcompanion.so -d /tmp/dove-apk
$NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf -lW \
  /tmp/dove-apk/lib/arm64-v8a/libcompanion.so | grep LOAD
```

`zipalign` should say `Verification successful`, and every `LOAD` line
should end in `0x4000`.

## Signing

A release APK has to be signed, always with the same key: Zapstore ties the
app to that key's certificate, and Android won't update an app signed with
another. Keep the keystore and its password backed up and out of the repo.

Create the keystore once, yourself:

```bash
keytool -genkey -v -keystore ~/keys/dove-release.jks -keyalg RSA -keysize 4096 \
  -validity 10000 -alias dove
```

Then write `companion/src-tauri/gen/android/keystore.properties` (gitignored;
the same password for the store and the key, as keytool sets by default):

```properties
password=<the keystore password>
keyAlias=dove
storeFile=/path/to/dove-release.jks
```

With that file there, the release build is signed; without it, it stays
unsigned. To check: `$ANDROID_HOME/build-tools/36.0.0/apksigner verify
--print-certs <apk>`.

## Publish to Zapstore

All of this is yours to do: zsp needs your Nostr key and, once, your
keystore. Don't give either to an agent.

1. Install zsp 2.0 or later (`go install github.com/zapstore/zsp/v2/cmd/zsp@latest`,
   or a release binary).
2. First time only: in `companion/`, run `zsp` (the wizard). It proves the
   APK's signing certificate belongs to your Nostr key (the claim) and may
   rewrite `zapstore.yaml`; keep the listing text as it is.
3. Attach the signed APK to the `dove-vX.Y.Z` GitHub release as
   `dove-X.Y.Z-android-arm64.apk` (`zapstore.yaml` takes only `dove-v*`
   releases and an asset matching `arm64…apk`).
4. Sign in to zsp with `SIGN_WITH` set to a `bunker://…` URL (recommended) or
   your `nsec1…`, in the environment or in `companion/.env` readable only by
   you (`chmod 600`), then:

```bash
cd companion
zsp check <the signed apk>    # listed? claim active? version code higher?
zsp publish
```

To publish an APK that isn't on GitHub, point `release_source` in
`zapstore.yaml` at the local file instead (zsp then uploads it to Blossom),
and don't commit that change.
