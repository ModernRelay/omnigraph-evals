#!/bin/sh
# Build the base image every task starts FROM. Extra arguments go to docker
# build. When overriding OMNIGRAPH_VERSIONS, include DEFAULT_VERSION and
# every release pinned by the jobs you plan to run.
set -eu
cd "$(dirname "$0")/.."
exec docker build -f images/base/Dockerfile -t omnigraph-evals-base:latest "$@" .
