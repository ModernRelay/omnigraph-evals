"""Suites made from a source: a repository of graphs and the questions they
answer, or a public benchmark.

A source module (one per kind of source, in this package) reads its source,
pinned in sources.toml, and returns fixtures and cases. A fixture is a graph: a
schema and a seed file. A case is a question about one fixture, how to write
the answer, the checks that grade it and a reference solution. `write` turns
them into Harbor tasks under generated/<suite>/, beside an image that holds the
fixtures, so every generated task has the shape of a hand-written one and runs
through the same prepare and check.

    uv run python -m omnigraph_evals.suites build cookbooks
    uv run harbor run -p generated/cookbooks -a oracle

Generated suites are derived, never committed: sources.toml pins what they come
from, and generated/<suite>/source.json records what a build read.
"""

import argparse
import hashlib
import importlib
import json
import shlex
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from omnigraph_evals import analyze, builds

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "generated"
SOURCES = ROOT / "sources.toml"
CACHE = builds.CACHE / "sources"
OMNIGRAPH = shutil.which("omnigraph") or "omnigraph"

PREAMBLE = (
    "You are in a project directory that holds an Omnigraph graph at `./graph.omni`. "
    "Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH."
)
CLOSING = (
    "Work only inside this directory. Do not ask questions: make reasonable choices "
    "and finish the task."
)


@dataclass(frozen=True)
class Fixture:
    name: str
    schema: Path  # the graph's .pg schema
    seed: Path  # its JSONL seed
    about: str  # what the graph holds, as the instruction says it


@dataclass(frozen=True)
class Case:
    name: str
    fixture: str
    question: str  # the question, with every value it needs
    answer: str  # how to write the answer
    checks: list
    solution: str  # the reference solution's shell lines, run in /app after eval-prepare
    tags: tuple = ()


def json_answer(columns=None):
    """How to write a JSON answer; `columns` says each row's values, in order."""
    if columns:
        return (
            "Write `answer.json`: a JSON list with one row per result, each row a list of "
            f"its {', '.join(columns)}."
        )
    return (
        "Write `answer.json`: a JSON list of rows, each row a list of the values the "
        "question asks for."
    )


def instruction(fixture, case):
    return (
        "\n\n".join(
            [PREAMBLE, f"The graph holds {fixture.about}.", case.question, case.answer, CLOSING]
        )
        + "\n"
    )


TASK_TOML = """version = "1.0"

[metadata]
area = {area}
fixture = {fixture}
tags = {tags}

[agent]
timeout_sec = 900.0

[verifier]
timeout_sec = 300.0

[environment]
build_timeout_sec = 600.0
cpus = 2
memory_mb = 4096
storage_mb = 10240
"""

TEST_SH = """#!/bin/sh
# Builds the workspace if no agent did (an oracle run), then checks it.
eval-prepare
exec eval-check
"""


def image(suite):
    return f"omnigraph-evals-{suite}:latest"


def write(suite, meta, fixtures, cases):
    """generated/<suite>/: one task per case, and _image/ with the fixtures."""
    out = OUT / suite
    if out.exists() and not (out / "source.json").is_file():
        raise SystemExit(f"{out} exists and is not a generated suite; not replacing it")
    names = [c.name for c in cases]
    if len(set(names)) != len(names):
        raise SystemExit(f"{suite}: case names repeat")
    by_name = {f.name: f for f in fixtures}
    errors = [
        f"{c.name}: {e}"
        for c in cases
        for e in ([f"no fixture {c.fixture}"] if c.fixture not in by_name else [])
        + [e for check in c.checks for e in analyze.eval_module().check_errors(check)]
    ]
    if errors:
        raise SystemExit(f"{suite}: malformed cases:\n" + "\n".join(errors))
    shutil.rmtree(out, ignore_errors=True)
    img = out / "_image"
    for f in fixtures:
        d = img / "fixtures" / f.name
        d.mkdir(parents=True)
        shutil.copyfile(f.schema, d / "schema.pg")
        shutil.copyfile(f.seed, d / "seed.jsonl")
    (img / "Dockerfile").write_text(
        f"FROM omnigraph-evals-base:latest\nCOPY fixtures /opt/eval/fixtures/{suite}\n"
    )
    for c in cases:
        t = out / c.name
        for d in ("environment", "solution", "tests"):
            (t / d).mkdir(parents=True)
        (t / "instruction.md").write_text(instruction(by_name[c.fixture], c))
        (t / "task.toml").write_text(
            TASK_TOML.format(
                area=json.dumps(f"{suite}/{c.fixture}"),
                fixture=json.dumps(f"{suite}/{c.fixture}"),
                tags=json.dumps(list(c.tags)),
            )
        )
        (t / "environment" / "Dockerfile").write_text(
            f"FROM {image(suite)}\nENV EVAL_FIXTURE={suite}/{c.fixture}\n"
        )
        solve = t / "solution" / "solve.sh"
        solve.write_text(f"#!/bin/sh\nset -e\neval-prepare\ncd /app\n{c.solution.rstrip()}\n")
        test = t / "tests" / "test.sh"
        test.write_text(TEST_SH)
        for f in (solve, test):
            f.chmod(0o755)
        (t / "tests" / "checks.json").write_text(json.dumps(c.checks, indent=2) + "\n")
    (out / "source.json").write_text(
        json.dumps(
            {
                **meta,
                "omnigraph": omnigraph_version(),
                "fixtures": len(fixtures),
                "tasks": len(cases),
            },
            indent=1,
        )
        + "\n"
    )
    return out


def build_image(suite):
    subprocess.run(
        ["docker", "build", "-q", "-t", image(suite), str(OUT / suite / "_image")], check=True
    )


# What a source reads: pinned downloads and checkouts, cached by content.


def fetch(url, sha256, name):
    """A download, checked against its sha256 and kept under CACHE."""
    d = CACHE / "files" / sha256[:16]
    f = d / name
    if f.is_file() and builds.sha256(f) == sha256:
        return f
    d.mkdir(parents=True, exist_ok=True)
    part = f.with_suffix(f.suffix + ".part")
    with urllib.request.urlopen(url, timeout=600) as r, part.open("wb") as w:
        shutil.copyfileobj(r, w, 1 << 20)
    got = builds.sha256(part)
    if got != sha256:
        part.unlink()
        raise SystemExit(f"{url}: sha256 {got}, expected {sha256}")
    part.rename(f)
    return f


def checkout(repo, ref):
    """A git repository at one commit, kept under CACHE."""
    d = CACHE / "git" / hashlib.sha256(f"{repo}@{ref}".encode()).hexdigest()[:16]
    if not (d / ".git").is_dir():
        shutil.rmtree(d, ignore_errors=True)
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", repo, str(d)], check=True)
        subprocess.run(["git", "-C", str(d), "checkout", "-q", ref], check=True)
    head = subprocess.run(
        ["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    if not head.startswith(ref):
        raise SystemExit(f"{repo}: checkout is at {head}, expected {ref}")
    return d


# A local graph, built with the host's CLI, to read what a case's answer looks
# like and to check a converted fixture against its source.


def omnigraph_version():
    r = subprocess.run([OMNIGRAPH, "--version"], capture_output=True, text=True, check=False)
    return r.stdout.strip()


class Graph:
    def __init__(self, schema, seed):
        self.dir = Path(tempfile.mkdtemp(prefix="og-suite-"))
        self.target = str(self.dir / "g.omni")
        run([OMNIGRAPH, "init", "--schema", str(schema), self.target])
        limit = max(2 * Path(seed).stat().st_size, 1 << 25)  # a seed past the 32 MiB defaults
        run(
            [
                OMNIGRAPH,
                "load",
                "--data",
                str(seed),
                "--mode",
                "overwrite",
                "--set",
                f"load_source_max_bytes={limit}",
                "--set",
                f"write_max_bytes={limit}",
                "--target",
                self.target,
            ]
        )
        run([OMNIGRAPH, "index", "build", "--target", self.target])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        shutil.rmtree(self.dir, ignore_errors=True)

    def query(self, text, name, params=None):
        """(columns, rows): a query's columns and its rows as lists, None where a
        value is null."""
        f = self.dir / "q.gq"
        f.write_text(text)
        r = run(
            [
                OMNIGRAPH,
                "query",
                name,
                "--query",
                str(f),
                "--params",
                json.dumps(params or {}),
                "--target",
                self.target,
                "--format",
                "json",
            ]
        )
        result = json.loads(r.stdout)
        columns = result.get("columns", [])
        return columns, [[row.get(c) for c in columns] for row in result.get("rows", [])]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode:
        raise SystemExit(f"{shlex.join(cmd)} failed:\n{r.stderr.strip()[-2000:]}")
    return r


def main():
    p = argparse.ArgumentParser(prog="python -m omnigraph_evals.suites")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write generated/<suite>/ and build its image")
    b.add_argument("suite", help="a table of sources.toml")
    b.add_argument("--no-image", action="store_true", help="write the tasks only")
    sub.add_parser("list", help="the suites sources.toml defines")
    args = p.parse_args()
    config = tomllib.loads(SOURCES.read_text())
    if args.cmd == "list":
        for name, c in config.items():
            print(f"{name}\t{c['source']}")
        return
    if args.suite not in config:
        raise SystemExit(f"no suite {args.suite} in {SOURCES.name}: {', '.join(config)}")
    c = config[args.suite]
    module = importlib.import_module(f"omnigraph_evals.suites.{c['source']}")
    meta, fixtures, cases = module.load(c)
    out = write(args.suite, {"suite": args.suite, **meta}, fixtures, cases)
    print(f"{out.relative_to(ROOT)}: {len(cases)} tasks on {len(fixtures)} graphs")
    if not args.no_image:
        build_image(args.suite)
        print(f"built {image(args.suite)}")
