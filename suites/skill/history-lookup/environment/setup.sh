omnigraph mutate -e 'query u() { update Person set { level: 4 } where slug = "bob" }' --target ./graph.omni >/dev/null
