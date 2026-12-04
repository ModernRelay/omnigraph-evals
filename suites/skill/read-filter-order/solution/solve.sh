#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query senior_engineers() {
    match {
        $p: Person { role: "engineer" }
        $p.level >= 3
    }
    return { $p.name, $p.level }
    order { $p.level desc, $p.name asc }
}
GQ
