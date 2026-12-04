# The image every task builds on: the Omnigraph CLI versions an arm may choose,
# the fixtures, and the scripts that prepare an arm and check a task.
# Build from the repository root: scripts/build-base.sh
FROM ubuntu:24.04

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl python3 \
 && rm -rf /var/lib/apt/lists/*

# Each version in its own directory; `prepare` keeps the arm's and removes the rest.
ARG OMNIGRAPH_VERSIONS="v0.17.1 v0.18.0"
RUN set -eu; arch="$(uname -m | sed 's/aarch64/arm64/')"; \
    for v in $OMNIGRAPH_VERSIONS; do \
      mkdir -p "/opt/omnigraph/$v"; \
      base="https://github.com/ModernRelay/omnigraph/releases/download/$v/omnigraph-linux-$arch"; \
      curl -fsSL "$base.tar.gz" -o /tmp/og.tar.gz; \
      echo "$(curl -fsSL "$base.sha256" | cut -d' ' -f1)  /tmp/og.tar.gz" | sha256sum -c -; \
      tar -xzf /tmp/og.tar.gz -C "/opt/omnigraph/$v" omnigraph omnigraph-server; \
      rm /tmp/og.tar.gz; \
    done
# The version an arm gets when it names none.
ARG DEFAULT_VERSION=v0.18.0
ENV OMNIGRAPH_VERSION=$DEFAULT_VERSION

COPY fixtures /opt/eval/fixtures
COPY images/base/eval/omnigraph_eval.py /opt/eval/omnigraph_eval.py
RUN printf '#!/bin/sh\nexec python3 /opt/eval/omnigraph_eval.py prepare\n' > /usr/local/bin/eval-prepare \
 && printf '#!/bin/sh\nexec python3 /opt/eval/omnigraph_eval.py check\n' > /usr/local/bin/eval-check \
 && chmod +x /usr/local/bin/eval-prepare /usr/local/bin/eval-check

WORKDIR /app
