#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query client_team($client: String) {
    match {
        $o: Org
        $o.legal_name = $client
        $o funds $e
        $e.phase = "live"
        $a $s:staffed $e
        $s.ended is null
        $a.kind != "client_contact"
    }
    return { $a.display, sum($s.pct) as share }
}
GQ
omnigraph query client_team --query queries.gq --params '{"client":"Fjord Group 2"}' --target ./graph.omni --format json \
  | python3 -c 'import json,sys; [print(r["a.display"], int(r["share"])) for r in json.load(sys.stdin)["rows"]]' > answer.txt
