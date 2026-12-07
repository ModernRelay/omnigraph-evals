#!/bin/sh
set -e
eval-prepare
cd /app
omnigraph schema show --target ./graph.omni > next.pg
sed -i.bak 's/^    description: String @index$/    description: String @index\n    embedding: Vector(4)? @index/' next.pg
omnigraph schema plan --schema next.pg --target ./graph.omni >/dev/null
omnigraph schema apply --schema next.pg --target ./graph.omni
cat > set.gq <<'GQ'
query set_embedding($slug: String, $e: Vector(4)) {
    update Project set { embedding: $e } where slug = $slug
}
GQ
python3 - <<'PY'
import json, subprocess
for line in open("vectors.jsonl"):
    row = json.loads(line)
    subprocess.run(["omnigraph", "mutate", "set_embedding", "--query", "set.gq", "--target", "./graph.omni",
                    "--params", json.dumps({"slug": row["slug"], "e": row["embedding"]})],
                   check=True, capture_output=True)
PY
cat > queries.gq <<'GQ'
query similar_projects($team: String, $v: Vector(4)) {
    match {
        $t: Team { slug: $team }
        $t owns $p
    }
    return { $p.slug }
    order { nearest($p.embedding, $v) }
    limit 2
}
GQ
