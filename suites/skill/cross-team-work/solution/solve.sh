#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query cross_team_work() {
    match {
        $p: Person
        $p memberOf $t
        $p $w:worksOn $j
        not { $t owns $j }
    }
    return { $p.name, $j.title, $w.hours }
    order { $w.hours desc }
}
GQ
omnigraph query cross_team_work --query queries.gq --target ./graph.omni
