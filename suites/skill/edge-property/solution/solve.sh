#!/bin/sh
set -e
eval-prepare
cd /app
cat > queries.gq <<'GQ'
query project_hours($project: String) {
    match {
        $j: Project { slug: $project }
        $p $w:worksOn $j
    }
    return { $p.name, $w.hours }
    order { $w.hours desc }
}
GQ
