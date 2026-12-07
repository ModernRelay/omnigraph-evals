#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query people_named($slugs: [String]) {
    match {
        $p: Person
        $p.slug in $slugs
    }
    return { $p.name }
}
GQ
