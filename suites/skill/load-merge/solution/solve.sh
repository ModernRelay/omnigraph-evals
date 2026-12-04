#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph load --data updates.jsonl --mode merge --target ./graph.omni
