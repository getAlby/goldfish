# The reproducible board build: release.yml builds every release in this image,
# and anyone can rebuild a release with it and compare the hash (REPRODUCIBLE.md).
# Build it from the repository's root:
#   docker build --platform linux/amd64 -t goldfish-build -f firmware/Dockerfile .
# Every input is pinned: the base image by digest, Debian's packages by a
# snapshot date, PlatformIO and its Python packages by hash
# (.github/requirements/platformio.txt), the toolchain and LVGL by
# toolchain.sha256, the platform and libwally by commit (platformio.ini).
# linux/amd64 only: toolchain.sha256 pins the x86_64 Linux toolchain, and other
# toolchain builds give another file. On ARM, Docker runs it emulated.

# python:3.12.16-slim-trixie
FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# git, for version.py and the clone of the checkout, from Debian as it was on
# the snapshot date the base image was made from
RUN printf '%s\n' \
      'Types: deb' \
      'URIs: https://snapshot.debian.org/archive/debian/20261123T000000Z' \
      'Suites: trixie trixie-updates' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp' \
      '' \
      'Types: deb' \
      'URIs: https://snapshot.debian.org/archive/debian-security/20261123T000000Z' \
      'Suites: trixie-security' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp' \
      > /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 # The checkout mounted at /src belongs to another user: let git read it.
 && git config --system --add safe.directory '*' \
 && git config --system init.defaultBranch master

COPY .github/requirements/platformio.txt /opt/goldfish/platformio.txt
RUN python3 -m venv /opt/pio \
 && /opt/pio/bin/pip install --no-cache-dir --require-hashes -r /opt/goldfish/platformio.txt
ENV PATH=/opt/pio/bin:$PATH \
    PLATFORMIO_SETTING_ENABLE_TELEMETRY=no \
    PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL=0

COPY firmware/reproducible.py firmware/toolchain.sha256 /opt/goldfish/
RUN python3 /opt/goldfish/reproducible.py fetch /opt/goldfish/toolchain.sha256

ENTRYPOINT ["python3", "/opt/goldfish/reproducible.py", "build"]
