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
An answer line matches when it reads as the expected row's values joined by
spaces, ignoring case, spacing, a % sign and repeated lines. A gq source takes `"graph":
"start"` or `"final"` to read the other graph than its default.
"""

import json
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
CONFIG = Path("/logs/agent/sessions")  # Harbor's CLAUDE_CONFIG_DIR for Claude Code
MARK = Path("/opt/eval/prepared.json")
START = Path("/opt/eval/start")  # the task's graphs before the agent ran, for `expect`
ARM_SKILL = Path("/opt/eval/arm-skill")  # an arm's skill directory, uploaded by the agent class
DEFAULT_ARM = {"omnigraph": os.environ.get("OMNIGRAPH_VERSION", ""), "skill": "builtin"}
OPTIONS = ("hint", "help", "exportnote", "schemaguide", "agents", "global", "installed")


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


def contains(row, values):
    """Whether a result row holds every expected value; extra columns are allowed."""
    pool = [json.dumps(norm(v), sort_keys=True) for v in row]
    for v in values:
        key = json.dumps(norm(v), sort_keys=True)
        if key not in pool:
            return False
        pool.remove(key)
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


def shown(rows):
    return json.dumps(rows[:10])[:300] + (f" and {len(rows) - 10} more" if len(rows) > 10 else "")


SERVE_SKILL = r"""if [ "$1" = skill ] && { [ "$2" = show ] || [ "$2" = export ]; }; then
  verb=$2; shift 2; arg=
  for a in "$@"; do case "$a" in -*) ;; *) arg=$a ;; esac; done
  if [ "$verb" = show ]; then
    f="$SKILL/${arg:-SKILL.md}"
    if [ -f "$f" ]; then exec cat "$f"; fi
    echo "Error: the skill has no ${arg}; its files: $(cd "$SKILL" && find . -type f | sed 's|^\./||' | sort | paste -sd, - | sed 's/,/, /g')" >&2
    exit 1
  fi
  [ -n "$arg" ] || { echo "error: export needs a directory" >&2; exit 2; }
  mkdir -p "$arg" && cp -R "$SKILL"/. "$arg"/ && echo "exported the omnigraph skill to $arg"
  exit
fi
"""


REFUSE_SKILL = """if [ "$1" = skill ]; then echo "error: unrecognized subcommand 'skill'" >&2; exit 2; fi
"""


HINT = "hint: `omnigraph skill show` prints the guide to Omnigraph's query language, commands and errors"


START_HELP = """Answer a question from a graph:
  omnigraph schema show --target <graph>     the types, properties and edges
  omnigraph query --target <graph> -e '...'  select, count and order what you need
  omnigraph skill show                       the guide to the query language and commands
Query rather than export: export copies the whole graph, which can hold millions of records.
"""


EXPORT_OLD = "Export a full graph snapshot as JSONL"


EXPORT_ABOUT = "Write every node and edge as JSONL, for backup or moving a graph; to answer a question, query it"


EXPORT_NOTE = (
    "note: export writes every node and edge, and a graph can hold millions. To answer a "
    "question, query it: `omnigraph query --target <graph> -e '...'`; "
    "`omnigraph schema show` lists what it holds."
)


HELP_PART = r"""case "$1" in
  --help|-h|help) if [ "$#" -eq 1 ]; then
      cat "$LIBDIR/start-help.txt"; echo; "$LIB" "$@" | sed "s|$EXPORT_OLD|$EXPORT_ABOUT|"; exit $?
    fi ;;
esac
if [ "$#" -eq 0 ]; then
  { cat "$LIBDIR/start-help.txt"; echo; "$LIB" 2>&1 | sed "s|$EXPORT_OLD|$EXPORT_ABOUT|"; } >&2; exit 2
fi
if [ "$1" = export ] || { [ "$1" = help ] && [ "$2" = export ]; }; then
  for a in "$@"; do case "$a" in --help|-h|help)
    "$LIB" "$@" | sed "1s|.*|$EXPORT_ABOUT|"; exit $? ;; esac; done
fi
"""


SCHEMA_GUIDE = (
    "Designing or changing a schema? Read the guide first: "
    "`omnigraph skill show references/schema-design.md`"
)


SCHEMA_GUIDE_PART = r"""if [ "$1" = schema ] || [ "$1" = init ]; then
  case " $* " in
    *" --help "*|*" -h "*) cat "$LIBDIR/schema-guide.txt"; echo; "$LIB" "$@"; exit $? ;;
  esac
  case "$1 $2" in "schema plan"|init\ *) cat "$LIBDIR/schema-guide.txt" >&2 ;; esac
  "$LIB" "$@"; s=$?
  [ $s -eq 0 ] || case "$1 $2" in "schema plan"|init\ *) ;; *) cat "$LIBDIR/schema-guide.txt" >&2 ;; esac
  [ $s -eq 0 ] || [ -z "$HINT_LINE" ] || echo "$HINT_LINE" >&2
  exit $s
fi
"""


EXPORT_NOTE_PART = r"""if [ "$1" = export ]; then
  case " $* " in *" --help "*|*" -h "*) ;; *) cat "$LIBDIR/export-note.txt" >&2 ;; esac
fi
"""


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
    src = Path(version) if version.startswith("/") else VERSIONS / version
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
    """/usr/local/bin/omnigraph: the arm's skill source and simulated CLI changes
    around the arm's binary, as the eval's earlier runs had it."""
    lib = LIB / "omnigraph"
    if arm["skill"] == "none":
        body = REFUSE_SKILL
    elif arm["skill"] == "builtin":
        body = ""
    else:
        shutil.copytree(ARM_SKILL, LIB / "skill", dirs_exist_ok=True)
        body = f'SKILL="{LIB / "skill"}"\n' + SERVE_SKILL
    body += (
        f'LIB="{lib}"\nLIBDIR="{LIB}"\nEXPORT_OLD="{EXPORT_OLD}"\nEXPORT_ABOUT="{EXPORT_ABOUT}"\n'
    )
    if arm.get("help"):
        (LIB / "start-help.txt").write_text(START_HELP)
        body += HELP_PART
    if arm.get("schemaguide"):
        (LIB / "schema-guide.txt").write_text(SCHEMA_GUIDE + "\n")
        body += (
            f'HINT_LINE="{HINT.replace("`", chr(92) + "`")}"\n'
            if arm.get("hint")
            else "HINT_LINE=\n"
        )
        body += SCHEMA_GUIDE_PART
    if arm.get("exportnote"):
        (LIB / "export-note.txt").write_text(EXPORT_NOTE + "\n")
        body += EXPORT_NOTE_PART
    run = (
        (
            f'"{lib}" "$@"; s=$?\n'
            f'[ $s -eq 0 ] || [ "$1" = skill ] || echo "{HINT.replace("`", chr(92) + "`")}" >&2\n'
            "exit $s\n"
        )
        if arm.get("hint")
        else f'exec "{lib}" "$@"\n'
    )
    for name in ("omnigraph", "omnigraph-server"):
        target = Path("/usr/local/bin") / name
        target.unlink(missing_ok=True)
    wrapper = Path("/usr/local/bin/omnigraph")
    wrapper.write_text("#!/bin/sh\n" + body + run)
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
        sh(f"omnigraph load --data {seed} --mode overwrite --target ./graph.omni", env)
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
        CONFIG.mkdir(parents=True, exist_ok=True)
        (CONFIG / "CLAUDE.md").write_text(agent_file(onboarding, "global", values))


def install_skill(arm):
    """The skill where Claude Code loads skills; Harbor's agent copies
    ~/.claude/skills into its config folder before the agent starts."""
    if arm.get("installed"):
        sh(
            f"omnigraph skill export {Path.home() / '.claude' / 'skills' / 'omnigraph'} --force",
            cwd="/",
        )


def prepare():
    if MARK.is_file():
        return
    arm = {**DEFAULT_ARM, **json.loads(os.environ.get("EVAL_ARM") or "{}")}
    unknown = set(arm) - {"omnigraph", "skill", *OPTIONS}
    if unknown:
        sys.exit(f"unknown arm options: {sorted(unknown)}")
    arm["omnigraph"] = install_binaries(arm)
    write_wrapper(arm)
    build_workspace()
    keep_start()
    place_agent_files(arm)
    install_skill(arm)
    MARK.write_text(json.dumps(arm))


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
    if "answer" in actual:
        want = [[text(" ".join(str(norm(v)) for v in row))] for row in want]
    s = score(want, got, check.get("match", "set"))
    ok = s >= check.get("at_least", 1)
    return ok, round(s, 4), None if ok else f"got {shown(got)}; expected {shown(want)}"


def check():
    """Every check of the task, with the real CLI. reward.json holds Harbor's one
    reward, 1 when every check passes, so Harbor's mean, pass@k and regrade read
    it; details.json holds each check's outcome, score and why it failed."""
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
