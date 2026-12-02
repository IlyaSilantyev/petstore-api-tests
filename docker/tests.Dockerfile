# Test runner: uv + Python 3.12 plus `make`, so the container runs the same make targets as people and CI.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends make \
    && rm -rf /var/lib/apt/lists/*
