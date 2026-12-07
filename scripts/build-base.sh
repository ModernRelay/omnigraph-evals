#!/bin/sh
# Build the base image every task starts FROM. Extra arguments go to docker
# build, e.g. --build-arg OMNIGRAPH_VERSIONS="v0.17.1 v0.18.0".
set -eu
cd "$(dirname "$0")/.."
exec docker build -f images/base/Dockerfile -t omnigraph-evals-base:latest "$@" .
