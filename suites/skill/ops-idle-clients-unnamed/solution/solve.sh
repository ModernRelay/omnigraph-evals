#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query clients_without_live() {
    match {
        $o: Org
        not { $o funds $e  $e.phase = "live" }
    }
    return { $o.legal_name }
}
GQ
omnigraph query clients_without_live --query queries.gq --target ./graph.omni --format json \
  | python3 -c 'import json,sys; [print(r["o.legal_name"]) for r in json.load(sys.stdin)["rows"]]' > answer.txt
