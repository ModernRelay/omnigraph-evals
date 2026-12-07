#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query find_projects($q: String) {
    match {
        $p: Project
        search($p.description, $q)
    }
    return { $p.slug }
}
GQ
