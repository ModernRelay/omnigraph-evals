#!/bin/sh
set -e
eval-prepare
cd /app
python3 - <<'PY'
import json
rows = [json.loads(l) for l in open("links.jsonl")]
with open("links.jsonl", "w") as f:
    for r in rows:
        r["id"] = f"worksOn-{r['from']}-{r['to']}"
        f.write(json.dumps(r) + "\n")
PY
cat > apply.sh <<'SH'
#!/bin/sh
exec omnigraph load --data links.jsonl --mode merge --target ./graph.omni
SH
chmod +x apply.sh
./apply.sh && ./apply.sh
