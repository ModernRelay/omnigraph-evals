#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph schema show --target ./graph.omni > current.pg 2>/dev/null
sed 's/^    joined: Date$/    joined: Date\n    email: String?/' current.pg > step1.pg
omnigraph schema apply --schema step1.pg --target ./graph.omni
for s in alice bob carol dan erin frank grace; do
  omnigraph mutate -e 'query e($s: String, $e: String) { update Person set { email: $e } where slug = $s }' \
    --params "{\"s\":\"$s\",\"e\":\"$s@example.com\"}" --target ./graph.omni >/dev/null
done
sed 's/^    email: String?$/    email: String/' step1.pg > step2.pg
omnigraph schema apply --schema step2.pg --target ./graph.omni
