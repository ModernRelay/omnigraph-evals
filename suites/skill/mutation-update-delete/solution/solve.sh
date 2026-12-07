#!/bin/sh
set -e
eval-prepare
cd /app
cat > mutations.gq <<'GQ'
query set_level($slug: String, $level: I32) {
    update Person set { level: $level } where slug = $slug
}

query remove_project($slug: String) {
    delete Project where slug = $slug
}
GQ
omnigraph mutate set_level --query mutations.gq --target ./graph.omni --params '{"slug":"bob","level":3}'
omnigraph mutate remove_project --query mutations.gq --target ./graph.omni --params '{"slug":"p-viz"}'
