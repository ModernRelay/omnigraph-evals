"""BIRD: questions written for text-to-SQL over SQLite databases (the cleaned dev
split, dev_20251106), answered here from each database loaded as a graph.

Each database becomes a fixture through sqlite_graph, checked row by row
against the database before any task uses it. The expected answer is the gold
SQL's result on the same database, computed here and written into the task:
the truth is the SQL's, not a graph query's. Like BIRD's own evaluation, a
result is a set of rows, so the expected rows are kept once each.

The agent sees the question and BIRD's evidence (what its terms mean), not the
SQL, and may answer by any means the graph allows.
"""

import hashlib
import json
import shutil
import sqlite3
import time
import zipfile
from collections import defaultdict

from omnigraph_evals import builds
from omnigraph_evals.suites import CACHE, Case, Fixture, Graph, fetch, json_answer, sqlite_graph

ABOUT = (
    "the `{db}` database: one node type per table, one property per column (each "
    "property's description names its source table and column), and an edge for each "
    "declared foreign key"
)
MAX_ROWS = 200  # a gold result longer than this is a listing, not a question
SQL_SECONDS = 60


def database(archive, inside, db):
    """The database's SQLite file, out of the archive."""
    d = CACHE / "bird" / archive.parent.name  # the archive's own digest
    f = d / f"{db}.sqlite"
    if not f.is_file():
        d.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as z, z.open(f"{inside}/{db}/{db}.sqlite") as r:
            part = f.with_suffix(".part")
            with part.open("wb") as w:
                shutil.copyfileobj(r, w, 1 << 20)
            part.rename(f)
    return f


def fixture(db_file, db):
    """The database as a fixture: schema and seed, built and verified once per
    database file."""
    digest = builds.sha256(db_file)[:12]
    d = CACHE / "bird-fixtures" / f"{db}-{digest}"
    report = d / "report.json"
    if not report.is_file():
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        g = sqlite_graph.plan(db_file)
        (d / "schema.pg").write_text(sqlite_graph.schema(g))
        sqlite_graph.write_seed(db_file, g, d / "seed.jsonl")
        t = time.time()
        with Graph(d / "schema.pg", d / "seed.jsonl") as graph:
            loaded = round(time.time() - t, 1)
            problems = sqlite_graph.verify(db_file, g, graph)
        if problems:
            raise SystemExit(f"{db}: the graph does not hold the database:\n" + "\n".join(problems))
        report.write_text(
            json.dumps(
                {
                    "tables": {
                        t.source: {"type": t.name, "rows": t.rows, "key": t.key}
                        for t in g.tables.values()
                    },
                    "edges": {e.name: {"edges": e.edges, "dangling": e.dangling} for e in g.edges},
                    "dropped": g.dropped,
                    "load_seconds": loaded,
                },
                indent=1,
            )
        )
    return Fixture(db, d / "schema.pg", d / "seed.jsonl", about=ABOUT.format(db=db)), json.loads(
        report.read_text()
    )


def gold_rows(db_file, sql):
    """The gold SQL's rows, each once, in its order; None when it fails or runs long."""
    con = sqlite_graph.connect(db_file)
    start = time.time()
    con.set_progress_handler(lambda: int(time.time() - start > SQL_SECONDS), 10_000)
    try:
        rows = con.execute(sql).fetchall()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if any(isinstance(v, bytes) for r in rows for v in r):
        return None
    return [list(r) for r in dict.fromkeys(tuple(r) for r in rows)]


def pick(records, dbs, per_db):
    """per_db questions of each database, chosen by a hash of the question id so
    the choice is fixed and spread across difficulties."""
    by_db = defaultdict(list)
    for r in records:
        if r["db_id"] in dbs:
            by_db[r["db_id"]].append(r)
    for db in dbs:
        by_db[db].sort(key=lambda r: hashlib.sha256(str(r["question_id"]).encode()).hexdigest())
    return by_db


def load(config):
    q, a = config["questions"], config["databases"]
    records = json.loads(fetch(q["url"], q["sha256"], "questions.json").read_text())
    archive = fetch(a["url"], a["sha256"], "databases.zip")
    fixtures, cases, skipped, reports = [], [], [], {}
    for db in config["dbs"]:
        db_file = database(archive, a["inside"], db)
        fix, reports[db] = fixture(db_file, db)
        fixtures.append(fix)
        n = 0
        for r in pick(records, config["dbs"], config["per_db"])[db]:
            if n == config["per_db"]:
                break
            rows = gold_rows(db_file, r["SQL"])
            if rows is None or not rows or len(rows) > MAX_ROWS:
                skipped.append(
                    f"{db}/{r['question_id']}: gold SQL gave {'no result' if rows is None else len(rows)} rows"
                )
                continue
            n += 1
            question = r["question"].strip()
            if (r.get("evidence") or "").strip():
                question += f"\n\nEvidence: {r['evidence'].strip()}"
            cases.append(
                Case(
                    name=f"{db.replace('_', '-')}-{r['question_id']}",
                    fixture=db,
                    question=question,
                    answer=json_answer(),
                    checks=[{"actual": {"answer": "answer.json"}, "expect": {"rows": rows}}],
                    solution=f"cat > answer.json <<'JSON'\n{json.dumps(rows)}\nJSON",
                    tags=(db, r.get("difficulty", "")),
                )
            )
    meta = {
        "source": "bird",
        "questions": q["url"],
        "databases": a["url"],
        "per_db": config["per_db"],
        "graphs": reports,
        "skipped": skipped,
    }
    return meta, fixtures, cases
