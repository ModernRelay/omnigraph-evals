#!/bin/sh
set -e
eval-prepare
cd /app
prev=$(omnigraph commit list --target ./graph.omni --json | python3 -c 'import json,sys; d=json.load(sys.stdin); cs=d["commits"] if isinstance(d,dict) else d; print(cs[1]["graph_commit_id"])')
omnigraph query -e 'query b() { match { $p: Person { slug: "bob" } } return { $p.level } }' \
  --snapshot "$prev" --target ./graph.omni --format json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["rows"][0]["p.level"])' > answer.txt
