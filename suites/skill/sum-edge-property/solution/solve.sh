#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query team_hours() {
    match {
        $t: Team
        $t owns $j
        $p $w:worksOn $j
    }
    return { $t.name, sum($w.hours) as hours }
    order { hours desc }
}
GQ
