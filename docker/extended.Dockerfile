# Build the ordinary application image first; keep its runtime and identity boundary.
ARG BASE_IMAGE=bootstrap-graph:local
FROM node:24-bookworm-slim AS extended-node
FROM ${BASE_IMAGE}

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential file jq pkg-config poppler-utils ripgrep sqlite3 tree unzip zip \
    && rm -rf /var/lib/apt/lists/*
COPY --from=extended-node /usr/local/bin/node /usr/local/bin/node
COPY --from=extended-node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

COPY docker/extended-requirements.txt /tmp/extended-requirements.txt
# Do not upgrade or replace the protected Host's existing dependencies implicitly.
RUN python -m pip freeze > /tmp/host-constraints.txt \
    && python -m pip install --no-cache-dir -c /tmp/host-constraints.txt -r /tmp/extended-requirements.txt \
    && python -m pip check \
    && rm /tmp/host-constraints.txt /tmp/extended-requirements.txt
COPY --chmod=755 docker/worker-info.py /usr/local/bin/bootstrap-worker-info
RUN bootstrap-worker-info --check
LABEL org.opencontainers.image.description="Bootstrap Graph extended worker environment"
