#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph schema show --target ./graph.omni > current.pg 2>/dev/null
sed 's/enum(engineer, designer, manager)/enum(engineer, designer, manager, researcher)/' current.pg > next.pg
omnigraph schema apply --schema next.pg --target ./graph.omni
omnigraph mutate -e 'query a() { insert Person { slug: "ivy", name: "Ivy", role: "researcher", joined: date("2026-11-01") } insert MemberOf { from: "ivy", to: "t-data" } }' --target ./graph.omni
