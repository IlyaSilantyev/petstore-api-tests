# Test runner: uv + Python 3.12 plus `make`, so the container runs the same make targets as people and CI.
# uv 0.11.32 (the CI and local version) on Python 3.12 slim, pinned by its multi-arch index digest (M6.2 MIN-6).
# uv publishes no bookworm images for 0.11.x, so the base is Debian 13 (trixie). Upgrade: change the tag and the
# digest together; the digest is the index digest of the tag
#   (docker buildx imagetools inspect ghcr.io/astral-sh/uv:<version>-python3.12-trixie-slim).
FROM ghcr.io/astral-sh/uv:0.11.32-python3.12-trixie-slim@sha256:519357e414a4240af8b3ac657466c20f9d6041b5a3ce999d96fa9d576ef7fd29
RUN apt-get update \
    && apt-get install -y --no-install-recommends make \
    && rm -rf /var/lib/apt/lists/*
