"""The cookbooks: ModernRelay/omnigraph-cookbooks, one graph per use case, each
with a schema, a seed and the questions its site.json says the graph answers.
Each question names the stored query that answers it, so the expected answer is
that query's rows on the graph as the task gives it, read at check time.

The agent gets the graph and the question, not the stored queries: it must
write a query that answers it.
"""

import json
import re
import shlex

from omnigraph_evals.suites import Case, Fixture, Graph, checkout, gq, json_answer

ORACLE = """cat > reference.gq <<'GQ'
{block}
GQ
omnigraph query {name} --query reference.gq --params {params} --target ./graph.omni --format json \\
  | python3 -c 'import json,sys; r=json.load(sys.stdin); json.dump([[row.get(c) for c in r["columns"]] for row in r["rows"]], open("answer.json","w"))'
"""


def values(params):
    """The question's values, as a sentence."""
    if not params:
        return ""
    said = ", ".join(f"{k} {json.dumps(v)}" for k, v in params.items())
    return f" Answer it for {said}."


def load(config):
    repo = checkout(config["repo"], config["ref"])
    fixtures, cases, skipped = [], [], []
    for folder in sorted(p for p in repo.iterdir() if p.is_dir()):
        schema, seed, site = folder / "schema.pg", folder / "seed.jsonl", folder / "site.json"
        if not (schema.is_file() and seed.is_file() and site.is_file()):
            continue
        info = json.loads(site.read_text())
        queries = {}
        for f in sorted((folder / "queries").glob("*.gq")):
            queries.update(gq.blocks(f.read_text()))
        fixtures.append(Fixture(folder.name, schema, seed, about=info["sample"]))
        with Graph(schema, seed) as graph:
            for q in info.get("questions", []):
                name, params = q["query"], q.get("params", {})
                if name not in queries:
                    raise SystemExit(
                        f"{folder.name}: site.json names {name}, which no query file defines"
                    )
                block = queries[name]
                columns, rows = graph.query(block, name, params)
                if not rows:  # an empty answer is no test: writing [] would pass
                    skipped.append(f"{folder.name}/{name}: no rows")
                    continue
                said = gq.describe_columns(block, schema.read_text())
                answer = json_answer(
                    said if len(said) == len(columns) else [f"`{c}`" for c in columns]
                )
                limit = re.findall(r"\blimit\s+(\d+)", block)
                if limit and len(rows) == int(limit[-1]):  # cut short: say how many
                    answer += f" List the top {limit[-1]}."
                cases.append(
                    Case(
                        name=f"{folder.name}-{name.replace('_', '-')}",
                        fixture=folder.name,
                        question=q["q"] + values(params),
                        answer=answer,
                        checks=[
                            {
                                "actual": {"answer": "answer.json"},
                                "expect": {"gq": block, "params": params},
                            }
                        ],
                        solution=ORACLE.format(
                            block=block, name=name, params=shlex.quote(json.dumps(params))
                        ),
                        tags=(folder.name,),
                    )
                )
    meta = {"source": "cookbooks", "repo": config["repo"], "ref": config["ref"], "skipped": skipped}
    return meta, fixtures, cases
