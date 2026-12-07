#!/bin/sh
set -e
eval-prepare
cd /app
cat > mutations.gq <<'GQ'
query leave_teams($slug: String) {
    delete MemberOf where @src = $slug
}

query join_team($slug: String, $team: String) {
    insert MemberOf { from: $slug, to: $team }
}
GQ
omnigraph mutate leave_teams --query mutations.gq --target ./graph.omni --params '{"slug":"bob"}'
omnigraph mutate join_team --query mutations.gq --target ./graph.omni --params '{"slug":"bob","team":"t-web"}'
