#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query mentoring_tree($who: String) {
    match {
        $m: Person { slug: $who }
        $m mentors{1,3} $p
    }
    return { $p.name }
}
GQ
