"""Inside every trial's container: prepare an arm's workspace, and check a task.

`prepare` reads the arm from $EVAL_ARM (JSON, written by the agent class) and is
idempotent, so the agent, the reference solution and the checks can all call it
and the workspace is built once, by the arm's own CLI. `check` runs a task's
checks (/tests/checks.json) with the real CLI and writes the verifier's
reward.json. Standard library only.

A check reads an `actual` result, compares it with what to `expect` by a
`match`, and scores it from 0 to 1:

  actual    {"gq": "query q() {...}", "params": {...}}  a query on the graph as the agent left it
            {"query": "name", "file": "queries.gq", "params": {...}}  a query the agent wrote
            {"answer": "answer.txt"}  the agent's answer, one row per line
            {"answer": "answer.json"}  the agent's answer, a JSON list of rows
            {"sh": "..."}  a command's exit status, with no expect or match
  expect    {"rows": [[...], ...]}  the right rows, written in the task
            {"gq": "...", "params": {...}}  the right rows, read from the graph as the
                                   task gave it, before the agent ran
  match     "set" (default): the same rows in any order; "ordered": the same rows
            in order; "contains": at least the expected rows
  at_least  the score that passes (default 1). The score is F1 over rows, or
            recall for "contains", so it gives partial credit for a ranked or
            long answer while the reward stays the all-or-nothing pass@k needs.

A row matches when it holds every expected value; extra columns are allowed.
Numbers match within a relative 1e-6, and a number written as text matches the
number. An answer line matches when it reads as the expected row's values joined by
spaces, ignoring case, spacing, a % sign and repeated lines. A JSON answer row is a
list of values (an object gives its values, a lone value is a row of one). A gq
source takes `"graph": "start"` or `"final"` to read the other graph than its default.
"""

import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from pathlib import Path

VERSIONS = Path("/opt/omnigraph")  # one directory per installed CLI version
LIB = Path("/opt/eval/lib")  # the arm's own binaries
FIXTURES = Path("/opt/eval/fixtures")
TASK = Path("/opt/task")  # the task's setup.sh and files/
WORK = Path("/app")  # where Harbor runs the agent
MARK = Path("/opt/eval/prepared.json")
START = Path("/opt/eval/start")  # the task's graphs before the agent ran, for `expect`
ARM_SKILL = Path("/opt/eval/arm-skill")  # an arm's skill directory, uploaded by the agent class
DEFAULT_ARM = {"omnigraph": os.environ.get("OMNIGRAPH_VERSION", ""), "skill": "builtin"}
OPTIONS = ("agents", "global", "installed")  # each on when true


def strip_skill(binary, files):
    """Blank the skill files the binary embeds, so an arm that must not see the
    skill cannot reach it by running the binary directly or reading its bytes
    (`strings`). Agents in the control did both: the wrapper names the binary's path."""
    data = bytearray(binary.read_bytes())
    for name, body in files:
        if data.count(body) != 1:
            sys.exit(f"cannot strip {name}: found {data.count(body)} copies in {binary}")
        at = data.find(body)
        data[at : at + len(body)] = b" " * len(body)
    binary.write_bytes(bytes(data))


def norm(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [norm(v) for v in value]
    return value


def number(value):
    """A value as a number, or None: an int or float, or text that reads as one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return value
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def same(want, got):
    """Whether two values are the same answer: equal, or numbers within a
    relative 1e-6 of each other (an aggregate's last digits differ by engine)."""
    a, b = number(want), number(got)
    if (
        a is not None
        and b is not None
        and (isinstance(want, int | float) or isinstance(got, int | float))
    ):
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return json.dumps(norm(want), sort_keys=True) == json.dumps(norm(got), sort_keys=True)


def contains(row, values):
    """Whether a result row holds every expected value, each in a column of its
    own; extra columns are allowed."""
    pool = list(row)
    for v in values:
        hit = next((i for i, g in enumerate(pool) if same(v, g)), None)
        if hit is None:
            return False
        del pool[hit]
    return True


def text(value):
    """A value as an answer file holds it: case, spacing and a % sign ignored."""
    return " ".join(str(value).replace("%", " ").casefold().split())


def matched(want, got, ordered):
    """How many expected rows the result holds, each in a row of its own (and in
    its own place, if ordered)."""
    if ordered:
        return sum(contains(g, w) for w, g in zip(want, got))
    unused = list(got)
    n = 0
    for w in want:
        hit = next((g for g in unused if contains(g, w)), None)
        if hit is not None:
            unused.remove(hit)
            n += 1
    return n


def score(want, got, match):
    """1 when the result is right. Below that, recall for "contains", else F1, so
    a missing row and an extra row cost the same."""
    n = matched(want, got, match == "ordered")
    if match == "contains":
        return n / len(want) if want else 1.0
    return 2 * n / (len(want) + len(got)) if want or got else 1.0


SOURCES = {
    "sh": {"sh"},
    "gq": {"gq", "params", "graph"},
    "query": {"query", "file", "params"},
    "answer": {"answer"},
}
MATCHES = ("set", "ordered", "contains")


def source_errors(source, where, kinds):
    if not isinstance(source, dict) or len(set(source) & set(kinds)) != 1:
        return [f"{where} must name one of {', '.join(kinds)}"]
    kind = next(k for k in kinds if k in source)
    errors = [f"{where}.{k} is not a {kind} key" for k in sorted(set(source) - SOURCES[kind])]
    if kind == "gq" and not re.search(r"\bquery\s+\w+", source["gq"]):
        errors.append(f"{where}.gq defines no query")
    if kind == "query" and "file" not in source:
        errors.append(f"{where} names no file")
    if source.get("graph", "start") not in ("start", "final"):
        errors.append(f"{where}.graph is start or final")
    if not isinstance(source.get("params", {}), dict):
        errors.append(f"{where}.params is an object")
    return errors


def check_errors(check):
    """What is wrong with a check's shape; empty when it is well formed."""
    if not isinstance(check, dict):
        return ["a check is an object"]
    errors = [
        f"{k} is not a check key"
        for k in sorted(set(check) - {"actual", "expect", "match", "at_least"})
    ]
    errors += source_errors(check.get("actual"), "actual", ("sh", "gq", "query", "answer"))
    if "sh" in (check.get("actual") or {}):
        if set(check) & {"expect", "match", "at_least"}:
            errors.append("an sh check passes on exit status: no expect, match or at_least")
        return errors
    expect = check.get("expect")
    if isinstance(expect, dict) and "rows" in expect:
        rows = expect["rows"]
        if set(expect) != {"rows"} or not (
            isinstance(rows, list) and all(isinstance(r, list) for r in rows)
        ):
            errors.append("expect.rows is a list of rows, each a list of values")
    else:
        errors += source_errors(expect, "expect", ("rows", "gq"))
    if check.get("match", "set") not in MATCHES:
        errors.append(f"match is one of {', '.join(MATCHES)}")
    at_least = check.get("at_least", 1)
    if isinstance(at_least, bool) or not isinstance(at_least, int | float) or not 0 < at_least <= 1:
        errors.append("at_least is a number above 0, at most 1")
    return errors


class CheckFailed(Exception):
    pass


def graph(source, default):
    """The graph a source reads: the workspace's as the agent left it ("final"),
    or as the task gave it ("start")."""
    target = os.environ.get("EVAL_TARGET", "./graph.omni")
    if source.get("graph", default) == "final":
        return target
    start = START / Path(target).name
    if not start.exists():
        raise CheckFailed(f"the task gave no {target} to compute the expected rows from")
    return str(start)


def read_rows(source, default_graph):
    """The rows a source holds, each a list of values."""
    if "answer" in source:
        f = WORK / source["answer"]
        if not f.is_file():
            raise CheckFailed(f"{source['answer']} was not written")
        if f.suffix == ".json":
            return json_rows(f)
        lines = dict.fromkeys(text(line) for line in f.read_text(errors="replace").splitlines())
        return [[line] for line in lines if line]  # a repeated line counts once
    if "query" in source:
        file, name = WORK / source["file"], source["query"]
        if not file.exists():
            raise CheckFailed(f"{source['file']} was not written")
    else:
        file = Path(tempfile.mkdtemp()) / "check.gq"
        file.write_text(source["gq"])
        name = re.search(r"\bquery\s+(\w+)", source["gq"]).group(1)
    params = shlex.quote(json.dumps(source.get("params", {})))
    target = graph(source, default_graph)
    r = sh(
        f"omnigraph query {name} --query {file} --params {params} --target {target} --format json",
        check=False,
    )
    if r.returncode:
        raise CheckFailed(r.stderr.strip()[-400:])
    try:
        result = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise CheckFailed(f"unparseable output: {r.stdout[:200]}") from None
    columns = result.get("columns", [])
    return [[row.get(c) for c in columns if c in row] for row in result.get("rows", [])]


def json_rows(f):
    """The rows of a JSON answer: a list whose items are rows (lists), objects
    (their values, in order) or lone values (a row of one)."""
    try:
        data = json.loads(f.read_text(errors="replace"))
    except json.JSONDecodeError as e:
        raise CheckFailed(f"{f.name} is not JSON: {e}") from None
    if not isinstance(data, list):
        raise CheckFailed(f"{f.name} holds a {type(data).__name__}, not a list of rows")
    return [
        list(r.values()) if isinstance(r, dict) else r if isinstance(r, list) else [r] for r in data
    ]


def shown(rows):
    return json.dumps(rows[:10])[:300] + (f" and {len(rows) - 10} more" if len(rows) > 10 else "")


HINT = "hint: `omnigraph skill show` prints the guide to Omnigraph's query language, commands and errors"


START_HELP = """Answer a question from a graph:
  omnigraph schema show --target <graph>     the types, properties and edges
  omnigraph query --target <graph> -e '...'  select, count and order what you need
  omnigraph skill show                       the guide to the query language and commands
"""


EXPORT_OLD = "Export a full graph snapshot as JSONL"


EXPORT_ABOUT = "Write every node and edge as JSONL, for backup or moving a graph; to answer a question, query it"


EXPORT_NOTE = (
    "note: export writes every node and edge, and a graph can hold millions. To answer a "
    "question, query it: `omnigraph query --target <graph> -e '...'`; "
    "`omnigraph schema show` lists what it holds."
)


SCHEMA_GUIDE = (
    "Designing or changing a schema? Read the guide first: "
    "`omnigraph skill show references/schema-design.md`"
)


NO_HELP = r"(?!.*\s(--help|-h)(\s|$))"  # a regex part: the call asks for no help


# A CLI change is a named list of output rules. A rule edits one output stream
# of the calls it applies to:
#   when    {"args": a regex searched in the call's arguments joined by spaces,
#            "exit": "ok" or "fail"}; both optional
#   stream  "stdout" or "stderr"
#   edit    one of "prepend": text, "append": text (each skipped when the stream
#           already holds the text, so a CLI that ships it shows it once), or
#           "sub": a regex, with "with": its replacement (Python re, multiline)
# An arm's `cli` lists changes by name from this table, or as
# {"name": ..., "rules": [...]}; every rule applies in that order.
CHANGES = {
    "hint": [  # shipped in v0.18.1 (ModernRelay/omnigraph#1663)
        {"when": {"args": r"^(?!skill(\s|$))", "exit": "fail"}, "stream": "stderr", "append": HINT},
    ],
    "help": [  # shipped in v0.18.1 (ModernRelay/omnigraph#1676)
        {
            "when": {"args": r"^(--help|-h|help)$"},
            "stream": "stdout",
            "prepend": START_HELP + "\n",
        },
        {
            "when": {"args": r"^(--help|-h|help)$"},
            "stream": "stdout",
            "sub": EXPORT_OLD,
            "with": EXPORT_ABOUT,
        },
        {"when": {"args": r"^$"}, "stream": "stderr", "prepend": START_HELP + "\n"},
        {"when": {"args": r"^$"}, "stream": "stderr", "sub": EXPORT_OLD, "with": EXPORT_ABOUT},
        {
            "when": {"args": r"^(export(\s.*)?\s(--help|-h|help)(\s|$)|help export(\s|$))"},
            "stream": "stdout",
            "sub": r"\A.*",
            "with": EXPORT_ABOUT,
        },
    ],
    "exportnote": [
        {"when": {"args": r"^export(?!\S)" + NO_HELP}, "stream": "stderr", "prepend": EXPORT_NOTE},
    ],
    "schemaguide": [
        {
            "when": {"args": r"^(schema|init)(?!\S).*\s(--help|-h)(\s|$)"},
            "stream": "stdout",
            "prepend": SCHEMA_GUIDE + "\n\n",
        },
        {
            "when": {"args": r"^(schema\s+plan|init)(?!\S)" + NO_HELP},
            "stream": "stderr",
            "prepend": SCHEMA_GUIDE,
        },
        {
            "when": {"args": r"^schema(?!\S)(?!\s+plan(?!\S))" + NO_HELP, "exit": "fail"},
            "stream": "stderr",
            "append": SCHEMA_GUIDE,
        },
    ],
}
EDITS = ("prepend", "append", "sub")


def rule_errors(rule):
    """What is wrong with an output rule; empty when it is well formed."""
    if not isinstance(rule, dict):
        return ["a rule is an object"]
    keys = {"when", "stream", "with", *EDITS}
    errors = [f"{k} is not a rule key" for k in sorted(set(rule) - keys)]
    when = rule.get("when", {})
    if not isinstance(when, dict) or set(when) - {"args", "exit"}:
        errors.append("when holds only args and exit")
        when = {}
    try:
        re.compile(when.get("args", ""))
    except (re.error, TypeError) as e:
        errors.append(f"when.args is not a regex: {e}")
    if when.get("exit", "ok") not in ("ok", "fail"):
        errors.append("when.exit is ok or fail")
    if rule.get("stream") not in ("stdout", "stderr"):
        errors.append("stream is stdout or stderr")
    edits = [k for k in EDITS if k in rule]
    if len(edits) != 1:
        errors.append("a rule has one edit: prepend, append or sub")
    elif not isinstance(rule[edits[0]], str) or not rule[edits[0]]:
        errors.append(f"{edits[0]} is text")
    if ("with" in rule) != ("sub" in rule):
        errors.append("sub and with go together")
    elif "sub" in rule and not isinstance(rule["with"], str):
        errors.append("with is text")
    elif "sub" in rule and isinstance(rule["sub"], str):
        try:  # as the wrapper applies it; a bad group reference fails even with no match
            re.compile(rule["sub"], re.MULTILINE).sub(rule["with"], "")
        except re.error as e:
            errors.append(f"sub and with do not make a substitution: {e}")
    return errors


def cli_changes(cli):
    """(changes, errors): an arm's `cli` as [{"name", "rules"}], each change
    given by name looked up in CHANGES."""
    if not isinstance(cli, list):
        return [], ["cli is a list of changes"]
    changes, errors = [], []
    for i, c in enumerate(cli):
        if isinstance(c, str):
            if c not in CHANGES:
                errors.append(f"cli {i + 1}: no change named {c}; named: {', '.join(CHANGES)}")
                continue
            c = {"name": c, "rules": CHANGES[c]}
        if not (
            isinstance(c, dict)
            and set(c) == {"name", "rules"}
            and isinstance(c["name"], str)
            and isinstance(c["rules"], list)
        ):
            errors.append(f"cli {i + 1}: a change is a name, or {{name, rules}}")
            continue
        for j, r in enumerate(c["rules"]):
            errors += [f"{c['name']} rule {j + 1}: {e}" for e in rule_errors(r)]
        changes.append(c)
    names = [c["name"] for c in changes]
    errors += [f"two changes named {n}" for n in sorted({n for n in names if names.count(n) > 1})]
    return changes, errors


AGENT_FILES = {
    "global": "**The user's global agent file.**",
    "agents": "**The project's agent file.**",
}


FILLS = {
    "<what it holds>": "holds",
    "<One sentence on what the graph is for.>": "purpose",
    "<the user's questions>": "questions",
    "<people, projects, decisions…>": "facts",
}


def agent_file(onboarding, which, values):
    """The agent file onboarding tells the agent to write (`agents` or
    `global`), cut from the arm's own `references/onboarding.md` and filled with
    the fixture's `agents.toml`, so the eval measures the template the skill
    ships rather than a copy of it."""
    text = onboarding[onboarding.index(AGENT_FILES[which]) :]
    block = re.search(r"\n( *)```markdown\n(.*?)\n\1```", text, re.DOTALL)
    body = textwrap.dedent(block.group(2))
    for placeholder, key in FILLS.items():
        body = body.replace(placeholder, values[key])
    body = re.sub(r"(?<![\w-])brain(?![\w-])", values["target"], body)
    if re.search(r"<(?!topic>|name>)[^>\n]+>", body):
        raise RuntimeError(
            f"unfilled placeholder in onboarding's {which} template: "
            + re.search(r"<(?!topic>|name>)[^>\n]+>", body).group(0)
        )
    return body + "\n"


def sh(cmd, env=None, cwd=WORK, check=True):
    r = subprocess.run(
        cmd,
        shell=True,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    if check and r.returncode:
        sys.exit(f"failed: {cmd}\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    return r


def built_in_skill_files(binary):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(binary), "skill", "export", tmp], check=True, capture_output=True)
        # build.rs embeds every file but dot-files; export adds a dot-file of its own
        return [
            (str(f.relative_to(tmp)), f.read_bytes())
            for f in sorted(Path(tmp).rglob("*"))
            if f.is_file() and not f.name.startswith(".")
        ]


def install_binaries(arm):
    """The arm's CLI in /opt/eval/lib, with the built-in skill blanked unless the
    arm runs it; every other installed version is removed, so nothing in the
    container still carries a skill the arm must not see."""
    version = arm.get("omnigraph") or os.environ["OMNIGRAPH_VERSION"]
    src = VERSIONS / version  # the image's releases, and builds the agent class uploads
    if not (src / "omnigraph").is_file():
        sys.exit(
            f"no omnigraph binary at {src}; installed: {sorted(p.name for p in VERSIONS.iterdir())}"
        )
    LIB.mkdir(parents=True, exist_ok=True)
    files = built_in_skill_files(src / "omnigraph") if arm["skill"] != "builtin" else []
    for name in ("omnigraph", "omnigraph-server"):
        if (src / name).is_file():
            shutil.copy2(src / name, LIB / name)
            if files:
                strip_skill(LIB / name, files)
    if (
        files
        and subprocess.run(
            [str(LIB / "omnigraph"), "skill", "show"], capture_output=True, text=True, check=False
        ).stdout.strip()
    ):
        sys.exit("the blanked omnigraph still answers `skill show`")
    shutil.rmtree(VERSIONS, ignore_errors=True)
    return version


def write_wrapper(arm):
    """/usr/local/bin/omnigraph: wrapper.py, with the arm's skill source and the
    rules of its CLI changes, around the arm's binary."""
    if arm["skill"] not in ("none", "builtin"):
        shutil.copytree(ARM_SKILL, LIB / "skill", dirs_exist_ok=True)
    conf = {
        "binary": str(LIB / "omnigraph"),
        "skill": arm["skill"] if arm["skill"] in ("none", "builtin") else "dir",
        "skill_dir": str(LIB / "skill"),
        "rules": [r for c in arm["cli"] for r in c["rules"]],
    }
    (LIB / "wrapper.json").write_text(json.dumps(conf, indent=1))
    for name in ("omnigraph", "omnigraph-server"):
        (Path("/usr/local/bin") / name).unlink(missing_ok=True)
    wrapper = Path("/usr/local/bin/omnigraph")
    shutil.copy2(Path(__file__).with_name("wrapper.py"), wrapper)
    wrapper.chmod(0o755)
    if (LIB / "omnigraph-server").is_file():
        Path("/usr/local/bin/omnigraph-server").symlink_to(LIB / "omnigraph-server")


def build_workspace():
    """The task's graph and files in /app, built by the arm's CLI."""
    fixture = os.environ.get("EVAL_FIXTURE", "none")
    WORK.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, FIXTURE=str(FIXTURES / (fixture if fixture != "none" else "company")))
    if fixture != "none":
        f = FIXTURES / fixture
        seed = f / "seed.jsonl"
        if not seed.is_file():
            seed = Path("/opt/eval/seed.jsonl")
            seed.write_text(sh(f"python3 -I {f / 'seed.py'}", cwd="/").stdout)
        sh(f"omnigraph init --schema {f / 'schema.pg'} ./graph.omni", env)
        # A seed may be larger than the CLI's default input limits (32 MiB each).
        limit = max(2 * seed.stat().st_size, 1 << 25)
        sh(
            f"omnigraph load --data {seed} --mode overwrite --set load_source_max_bytes={limit} "
            f"--set write_max_bytes={limit} --target ./graph.omni",
            env,
        )
        sh("omnigraph index build --target ./graph.omni", env)  # a load builds none
        if (f / "project").is_dir():
            shutil.copytree(f / "project", WORK, dirs_exist_ok=True)
    if (TASK / "files").is_dir():
        shutil.copytree(TASK / "files", WORK, dirs_exist_ok=True)
    if (TASK / "setup.sh").is_file():
        sh(f"sh {TASK / 'setup.sh'}", env)


def keep_start():
    """A copy of each graph the task gives, before the agent runs, so a check
    can read the right answer from the graph as it was."""
    for g in WORK.glob("*.omni"):
        shutil.copytree(g, START / g.name, symlinks=True)


def agent_home(what):
    """Where the trial's agent reads its `global` instructions file or its
    `skills`, as its class in omnigraph_evals/agent.py says."""
    return Path(json.loads(os.environ["EVAL_HOME"])[what]).expanduser()


def place_agent_files(arm):
    """Register the graph as a named target and write onboarding's agent files,
    cut from the arm's own onboarding guide."""
    fixture = os.environ.get("EVAL_FIXTURE", "none")
    values_file = FIXTURES / fixture / "agents.toml"
    if not (arm.get("agents") or arm.get("global")) or not values_file.is_file():
        return
    values = tomllib.loads(values_file.read_text())
    onboarding = sh("omnigraph skill show references/onboarding.md").stdout
    spec = json.dumps({"kind": "direct", "scope": "graph", "uri": f"file://{WORK / 'graph.omni'}"})
    r = subprocess.run(
        ["omnigraph", "target", "add", values["target"]],
        input=spec,
        text=True,
        capture_output=True,
        cwd=WORK,
        check=False,
    )
    if r.returncode:
        sys.exit(f"target add failed: {r.stderr}")
    if arm.get("agents"):
        (WORK / "AGENTS.md").write_text(agent_file(onboarding, "agents", values))
        (WORK / "CLAUDE.md").write_text("@AGENTS.md\n")
    if arm.get("global"):
        file = agent_home("global")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(agent_file(onboarding, "global", values))


def install_skill(arm):
    """The skill where the agent loads skills."""
    if arm.get("installed"):
        sh(f"omnigraph skill export {agent_home('skills') / 'omnigraph'} --force", cwd="/")


def prepare():
    if MARK.is_file():
        return
    arm = {**DEFAULT_ARM, **json.loads(os.environ.get("EVAL_ARM") or "{}")}
    unknown = set(arm) - {"omnigraph", "skill", "cli", *OPTIONS}
    if unknown:
        sys.exit(f"unknown arm options: {sorted(unknown)}")
    arm["cli"], errors = cli_changes(arm.get("cli", []))
    if errors:
        sys.exit("malformed arm cli:\n" + "\n".join(errors))
    arm["omnigraph"] = install_binaries(arm)
    write_wrapper(arm)
    build_workspace()
    keep_start()
    place_agent_files(arm)
    install_skill(arm)
    MARK.write_text(json.dumps(arm, indent=1))
    Path("/logs/agent").mkdir(parents=True, exist_ok=True)
    shutil.copy2(MARK, "/logs/agent/arm.json")  # the arm as it ran, rules and all


def run_check(check):
    """(ok, score, why): the check's actual rows against its expected rows."""
    actual = check["actual"]
    if "sh" in actual:
        r = sh(actual["sh"], check=False)
        ok = r.returncode == 0
        return ok, float(ok), None if ok else (r.stdout + r.stderr)[-400:]
    expect = check["expect"]
    try:
        got = read_rows(actual, "final")
        want = expect["rows"] if "rows" in expect else read_rows(expect, "start")
    except CheckFailed as e:
        return False, 0.0, str(e)
    if "answer" in actual and not actual["answer"].endswith(".json"):
        want = [[text(" ".join(str(norm(v)) for v in row))] for row in want]
    s = score(want, got, check.get("match", "set"))
    ok = s >= check.get("at_least", 1)
    return ok, round(s, 4), None if ok else f"got {shown(got)}; expected {shown(want)}"


def check():
    """Every check of the task, with the real CLI. reward.json holds Harbor's one
    reward, 1 when every check passes, so Harbor's mean, pass@k and regrade read
    it; details.json holds each check's outcome, score and why it failed."""
    # The arm's own binary, not the wrapper: its output rules change what the
    # agent reads, never what a check reads.
    os.environ["PATH"] = f"{LIB}{os.pathsep}{os.environ.get('PATH', '')}"
    checks = json.loads(Path("/tests/checks.json").read_text())
    errors = [f"check {i + 1}: {e}" for i, c in enumerate(checks) for e in check_errors(c)]
    if errors:
        sys.exit("malformed checks.json:\n" + "\n".join(errors))
    results = [run_check(c) for c in checks]
    out = Path("/logs/verifier")
    out.mkdir(parents=True, exist_ok=True)
    (out / "reward.json").write_text(json.dumps({"reward": int(all(ok for ok, _, _ in results))}))
    details = [{"ok": ok, "score": s, "why": why} for ok, s, why in results]
    (out / "details.json").write_text(json.dumps(details, indent=1))


if __name__ == "__main__":
    {"prepare": prepare, "check": check}[sys.argv[1]]()
