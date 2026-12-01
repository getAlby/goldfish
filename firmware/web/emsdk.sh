#!/usr/bin/env bash
# Installs emsdk 4.0.10 into the given directory with every download checked:
# emsdk itself by commit, the archives it installs against emsdk.sha256.
# Then: source <dir>/emsdk_env.sh && make -C web
set -euo pipefail
dir=$1
sums=$(cd "$(dirname "$0")" && pwd)/emsdk.sha256

git init -q "$dir"
git -C "$dir" fetch -q --depth 1 https://github.com/emscripten-core/emsdk.git 62a853cd3b3134398ce85cde8bb5cbb2ef0194cb   # tag 4.0.10
git -C "$dir" checkout -q FETCH_HEAD

mkdir -p "$dir/downloads"
while read -r sum name url; do
  curl -fsSL -o "$dir/downloads/$name" "$url"
  echo "$sum  $dir/downloads/$name" | sha256sum -c
done < <(grep -v '^#' "$sums")

# Keep the downloads, so emsdk installs the files checked above.
EMSDK_KEEP_DOWNLOADS=1 "$dir/emsdk" install 4.0.10
"$dir/emsdk" activate 4.0.10

# Nothing else was downloaded: every file there is one checked above.
for f in "$dir/downloads/"*; do
  grep -q "  ${f##*/}  " "$sums" || { echo "Not in emsdk.sha256: ${f##*/}"; exit 1; }
done
