#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query big_teams($least: I64) {
    match {
        $t: Team
        count { $p memberOf $t } >= $least
    }
    return { $t.name }
}
GQ
