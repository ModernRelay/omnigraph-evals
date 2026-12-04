#!/bin/sh
set -e
eval-prepare
cd /app
cat > mutations.gq <<'GQ'
query add_member($slug: String, $name: String, $role: String, $level: I32, $joined: Date, $team: String) {
    insert Person { slug: $slug, name: $name, role: $role, level: $level, joined: $joined }
    insert MemberOf { from: $slug, to: $team }
}
GQ
omnigraph mutate add_member --query mutations.gq --target ./graph.omni \
  --params '{"slug":"hana","name":"Hana","role":"engineer","level":1,"joined":"2026-11-25","team":"t-data"}'
