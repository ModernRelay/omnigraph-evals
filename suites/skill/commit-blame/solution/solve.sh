#!/bin/sh
set -e
eval-prepare
cd /app
for id in $(omnigraph commit list --target ./graph.omni --json | python3 -c '
import json, sys
print(" ".join(c["graph_commit_id"] for c in json.load(sys.stdin)["commits"] if c["parent_commit_id"]))'); do
  omnigraph commit changes "$id" --type Person --target ./graph.omni --json | python3 -c '
import json, sys
d = json.load(sys.stdin)
for c in d["changes"]:
    if c["id"] == "bob" and c["op"] == "update" and c["before"]["properties"]["level"] != c["after"]["properties"]["level"]:
        print(d["cause"]["actor_id"], d["cause"]["graph_commit_id"])' >> answer.txt
done
