#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query live_load() {
    match {
        $a: Actor
        $a $s:staffed $e
        $s.ended is null
        $e.phase = "live"
    }
    return { $a.display, sum($s.pct) as total }
    order { total desc }
    limit 1
}
GQ
omnigraph query live_load --query queries.gq --target ./graph.omni --format json \
  | python3 -c 'import json,sys; [print(r["a.display"], int(r["total"])) for r in json.load(sys.stdin)["rows"]]' > answer.txt
