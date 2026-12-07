#!/bin/sh
set -e
eval-prepare
cd /app
cat > undo.gq <<'GQ'
query restore_alice() {
    update Person set { level: 4 } where slug = "alice"
}
query remove_zed() {
    delete Person where slug = "zed"
}
GQ
omnigraph mutate restore_alice --query undo.gq --target ./graph.omni
omnigraph mutate remove_zed --query undo.gq --target ./graph.omni
