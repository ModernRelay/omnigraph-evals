#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph schema show --target ./graph.omni > next.pg
python3 - <<'PY'
s = open("next.pg").read()
s = s.replace("node Team {\n    slug: String @key\n    name: String\n",
              "node Team {\n    slug: String @key\n    name: String\n    logo: Blob?\n")
open("next.pg", "w").write(s)
PY
omnigraph schema plan --schema next.pg --target ./graph.omni >/dev/null
omnigraph schema apply --schema next.pg --target ./graph.omni
omnigraph blob put node Team t-core logo --file core-logo.png --target ./graph.omni
