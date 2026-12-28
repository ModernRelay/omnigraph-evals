# The image every task builds on: the Omnigraph CLI versions an arm may choose,
# the fixtures, and the scripts that prepare an arm and check a task.
# Build from the repository root: scripts/build-base.sh
FROM ubuntu:24.04

# What Harbor's Claude Code agent installs at setup (nodejs, npm, procps) and
# Claude Code itself, in the image: installing them in every trial took minutes
# and, eight trials at a time, passed Harbor's setup timeout.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl python3 bash nodejs npm procps \
 && rm -rf /var/lib/apt/lists/*
# Pinned, so two runs of one arm test the same agent; the agent's `version`
# option installs another at trial time. Bump it in its own change, with a run.
ARG CLAUDE_CODE_VERSION=2.1.337
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- "$CLAUDE_CODE_VERSION" \
 && /root/.local/bin/claude --version | grep -qF "$CLAUDE_CODE_VERSION" \
 && echo 'export PATH="$HOME/.local/bin:$PATH"' >> /root/.bashrc
ENV PATH="/root/.local/bin:$PATH"

# Each version in its own directory; `prepare` keeps the arm's and removes the rest.
# Keep pinned experiment versions available alongside the unpinned default.
ARG DEFAULT_VERSION=v0.18.1
ARG OMNIGRAPH_VERSIONS="v0.17.1 v0.18.0 $DEFAULT_VERSION"
RUN set -eu; arch="$(uname -m | sed 's/aarch64/arm64/')"; \
    for v in $OMNIGRAPH_VERSIONS; do \
      mkdir -p "/opt/omnigraph/$v"; \
      base="https://github.com/ModernRelay/omnigraph/releases/download/$v/omnigraph-linux-$arch"; \
      curl -fsSL "$base.tar.gz" -o /tmp/og.tar.gz; \
      echo "$(curl -fsSL "$base.sha256" | cut -d' ' -f1)  /tmp/og.tar.gz" | sha256sum -c -; \
      tar -xzf /tmp/og.tar.gz -C "/opt/omnigraph/$v" omnigraph omnigraph-server; \
      rm /tmp/og.tar.gz; \
    done
ENV OMNIGRAPH_VERSION=$DEFAULT_VERSION

# Codex, pinned as Claude Code is. After the CLI builds, so a bump keeps their layer.
ARG CODEX_VERSION=0.180.0
RUN npm install -g "@openai/codex@$CODEX_VERSION" \
 && npm cache clean --force \
 && codex --version | grep -qF "$CODEX_VERSION"

# Agents type `python` for a one-line script; without it Codex lost a call in a third
# of its trials to "command not found".
RUN ln -s python3 /usr/bin/python

COPY fixtures /opt/eval/fixtures
COPY images/base/eval/omnigraph_eval.py images/base/eval/wrapper.py /opt/eval/
RUN printf '#!/bin/sh\nexec python3 /opt/eval/omnigraph_eval.py prepare\n' > /usr/local/bin/eval-prepare \
 && printf '#!/bin/sh\nexec python3 /opt/eval/omnigraph_eval.py check\n' > /usr/local/bin/eval-check \
 && chmod +x /usr/local/bin/eval-prepare /usr/local/bin/eval-check

WORKDIR /app
