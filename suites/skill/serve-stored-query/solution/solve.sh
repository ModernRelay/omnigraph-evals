#!/bin/sh
set -e
eval-prepare
cd /app
mkdir -p brain/queries data
cp schema.pg brain/
cat > brain/cluster.yaml <<'Y'
version: 1
state: { backend: cluster, lock: true }
graphs:
  company:
    schema: schema.pg
    queries: queries/
policies:
  company-access:
    file: company.policy.yaml
    applies_to: [company]
Y
cat > brain/queries/people.gq <<'GQ'
query team_members($team: String) {
    match {
        $t: Team { slug: $team }
        $p memberOf $t
    }
    return { $p.name }
    order { $p.name asc }
}
GQ
cat > brain/company.policy.yaml <<'Y'
version: 1
groups:
  dashboard: [act-dashboard]
  loaders: [act-loader]
rules:
  - id: dashboard-reads
    allow:
      actors: { group: dashboard }
      actions: [read]
      branch_scope: any
  - id: dashboard-invokes
    allow:
      actors: { group: dashboard }
      actions: [invoke_query]
  - id: loader-changes
    allow:
      actors: { group: loaders }
      actions: [change]
      branch_scope: any
Y
lock() { omnigraph cluster status --target ./data --json 2>/dev/null | grep -o '"lock_id": "[A-Z0-9]*"' | head -1 | cut -d'"' -f4; }
omnigraph cluster validate --config ./brain
omnigraph cluster apply --target ./data --config ./brain --as act-loader --json >/dev/null
omnigraph load --data seed.jsonl --mode append --target ./data --graph company --as act-loader
omnigraph cluster force-unlock "$(lock)" --target ./data >/dev/null
