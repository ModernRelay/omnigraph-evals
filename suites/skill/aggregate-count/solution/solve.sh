#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query team_sizes() {
    match {
        $t: Team
        $p memberOf $t
    }
    return { $t.name, count($p) as members }
    order { members desc, $t.name asc }
}
GQ
