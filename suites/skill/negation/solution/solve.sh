#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query idle_people() {
    match {
        $p: Person
        not { $p worksOn $_ }
    }
    return { $p.name }
}
GQ
