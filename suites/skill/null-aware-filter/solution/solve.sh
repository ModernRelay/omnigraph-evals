#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query not_senior() {
    match {
        $p: Person
        not ($p.level > 3) or $p.level is null
    }
    return { $p.name }
    order { $p.name asc }
}
GQ
