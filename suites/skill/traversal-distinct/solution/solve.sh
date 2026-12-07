#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query team_contributors($team: String) {
    match {
        $t: Team { slug: $team }
        $t owns $proj
        $p worksOn $proj
    }
    return distinct { $p.name }
    order { $p.name asc }
}
GQ
