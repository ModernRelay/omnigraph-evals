#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph schema show --target ./graph.omni > current.pg 2>/dev/null
sed -e 's/^    title: String$/    name: String @rename_from("title")/' \
    -e 's/^    joined: Date$/    joined: Date\n    email: String?/' current.pg > next.pg
omnigraph schema plan --schema next.pg --target ./graph.omni --json >/dev/null
omnigraph schema apply --schema next.pg --target ./graph.omni
