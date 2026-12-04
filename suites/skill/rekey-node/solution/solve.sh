#!/bin/sh
set -e
eval-prepare
cd /app
cat > mutations.gq <<'GQ'
query add_franklin() {
    insert Person { slug: "franklin", name: "Frank", role: "engineer", joined: date("2024-06-01") }
    insert MemberOf { from: "franklin", to: "t-web" }
    insert WorksOn { from: "franklin", to: "p-site", hours: 35 }
    insert Mentors { from: "carol", to: "franklin" }
}

query drop_frank() {
    delete Person where slug = "frank"
}
GQ
omnigraph mutate add_franklin --query mutations.gq --target ./graph.omni
omnigraph mutate drop_frank --query mutations.gq --target ./graph.omni
