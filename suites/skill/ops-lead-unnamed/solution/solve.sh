#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query steers($label: String) {
    match {
        $w: Workstream
        $w.label = $label
        $a steers $w
    }
    return { $a.display }
}
GQ
omnigraph query steers --query queries.gq --params '{"label":"Retention policy"}' --target ./graph.omni --format json \
  | python3 -c 'import json,sys; [print(r["a.display"]) for r in json.load(sys.stdin)["rows"]]' > answer.txt
