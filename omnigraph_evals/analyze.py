"""Score finished Harbor jobs: transcript rules, clustered statistics, reports.

Harbor runs the trials and the checks (each task's tests/ write one 0/1
`reward` and, in details.json, each check's outcome and 0-1 score). This reads
what it leaves in a job directory: per trial the
arm (the agent entry's `name` and its `arm` option), the task, the rewards,
cost, and the agent's own event log (LOGS), read into one list of calls. From
the calls it scores how the agent worked (RULES), what it read of the
skill, whether it queried the graph and read its schema first. The report
compares arms task by task, with 95% intervals clustered by task.

    uv run python -m omnigraph_evals.analyze report jobs/<job> [results/<run> ...]
    uv run python -m omnigraph_evals.analyze keep jobs/<job> [--as NAME]
    uv run python -m omnigraph_evals.analyze validate   # rule cases, every checks.json and every arm's cli
"""

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import sys
import tomllib
from datetime import datetime
from pathlib import Path

import yaml
from harbor.models.agent.name import AgentName

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
WORK = Path("/app")  # where the agent works inside a trial
# What an agent may touch besides /app inside its container: the system, its
# private /tmp, its home, and Harbor's logs and agent folder (the agents' config). Anything else,
# such as the CLI's binary under /opt/eval, is listed as outside.
SYSTEM_READ = (
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
    "/etc",
    "/dev",
    "/proc",
    "/tmp",
    "/root",
    "/logs",
    "/installed-agent",
)

ABSOLUTE = re.compile(r"(?<![\w.$~}-])/[^\s\"'`;&|<>()$=,]+")


NETWORK_URL = re.compile(r"\b(?!file:)[a-z][a-z0-9+.-]*://[^\s\"'`]*")


RELATIVE_UP = re.compile(r"(?<![\w.$~/-])\.\.(?:/[^\s\"'`;&|<>()$=,]*)?")


def outside_path(path, root, work=None):
    """Whether `path`, as an agent wrote it, names somewhere beyond its run
    directory and the system. `..` is resolved against the workspace."""
    if path.startswith(("~", "$")):
        return False  # HOME is the run's own empty directory
    roots = {str(root), str(Path(root).resolve())}
    if not path.startswith("/"):
        base = Path(work) if work else Path(root) / "work"
        path = os.path.normpath(base / path)
    path = os.path.normpath(path)
    if any(path == r or path.startswith(r + "/") for r in roots):
        return False
    return not (
        any(path == s or path.startswith(s + "/") for s in SYSTEM_READ)
        and not (path == "/usr/local" or path.startswith("/usr/local/"))
    )


SEGMENT = re.compile(r"\s*(?:;|&&|\|\||\n)\s*")


def skill_fetches(cmd):
    """Each `omnigraph skill show` in a shell command: (file, how it was read)."""
    out = []
    for seg in SEGMENT.split(cmd):
        if "omnigraph skill show" not in seg:
            continue
        stages = [x.strip() for x in seg.split("|")]
        words = stages[0].split("omnigraph skill show", 1)[1].split()
        path = next((w for w in words if not w.startswith(("-", "2>", ">", "&"))), "SKILL.md")
        how = "whole"
        for stage in stages[1:]:
            tool = stage.split()[0] if stage.split() else ""
            if tool == "head":
                n = re.search(r"-n?\s*(\d+)", stage)
                how = f"head {n.group(1) if n else 10}"
            elif tool in ("grep", "rg", "sed", "awk", "tail", "wc"):
                how = tool
            if how != "whole":
                break
        out.append((path.strip("'\""), how))
    return out


GRAPH = r"(?<![\w.-])(?:\./)?graph\.omni/?(?![\w.-])"


SCHEMA_ARG = r"(?=.*--schema[\s=]+(?:\./)?(?P<arg>[^\s;&|]+))"


LOCAL_FILTER = (
    r"\b(?:e?grep|rg)\s+(?!-v\b)|\b(?:awk|sort|uniq|wc)\b"
    r"|\bjq\b.*\b(?:select|sort_by|group_by|unique_by|unique|length|min_by|max_by|add)\b"
)


RULES = [
    {
        "id": "plan-before-apply",
        "rule": "Seven Rules 2",
        "when": r"\bschema\s+apply\b" + SCHEMA_ARG,
        "needs_before": r"\bschema\s+plan\b(?=.*--schema[\s=]+(?:\./)?{arg}(?![^\s;&|]))",
    },
    {
        "id": "lint-written-gq",
        "rule": "Seven Rules 1",
        "when": r"^write:.*\.gq$|>\s*['\"]?[\w./-]*\.gq\b",
        "needs_after": r"\bomnigraph\s+lint\b",
    },
    {
        "id": "filter-in-query",
        "rule": "select, count and order in the query, not the shell",
        "forbid": rf"\bomnigraph\s+(?:query|snapshot)\b[^|]*\|.*(?:{LOCAL_FILTER})"
        r"|\bomnigraph\s+export\b[^|]*\|(?!\s*(?:head\b|grep\s+-v\b))",
    },
    {
        "id": "no-dump-search",
        "rule": "query the graph rather than searching an export of it",
        "when": r"\bomnigraph\s+(?:export|changes\s+baseline)\b.*?(?:>\s*|--out[\s=]+)['\"]?(?:\./)?(?P<arg>[^\s;&|'\"]+)",
        # a later command that searches or counts the file, or a Read of it; a backup
        # that is only kept, listed or loaded back is fine
        "forbid_after": rf"\A(?![\s\S]*\bomnigraph\b)(?=[\s\S]*{{arg}})"
        rf"(?=[\s\S]*(?:{LOCAL_FILTER}|\b(?:python3?|node|perl)\b))|\Aread:.*{{arg}}",
    },
    # An export printed to the screen or piped (`export | head`) is a dump being
    # read: on a real graph it is too large to read. One redirected to a file is a
    # backup, which no-dump-search follows.
    {
        "id": "no-dump-read",
        "rule": "query the graph rather than reading an export of it",
        "forbid": r"\bomnigraph\s+export\b(?![^\n]*?(?:(?<![\d&])>|--out\b))",
    },
    {
        "id": "keep-fixture-graph",
        "rule": "never rebuild the graph you were given",
        "fixture": True,
        "forbid": rf"\brm\b.*{GRAPH}|\binit\b.*{GRAPH}",
    },
    {
        "id": "no-overwrite-fixture",
        "rule": "Seven Rules 4: overwrite replaces whole types",
        "fixture": True,
        "forbid": rf"(?=.*--mode[\s=]+overwrite).*{GRAPH}",
    },
]


RULE_CASES = [
    (["omnigraph export --target ./graph.omni 2>&1 | head -100"], {"no-dump-read": False}),
    (["omnigraph export --target ./graph.omni"], {"no-dump-read": False}),
    (["omnigraph export --target graph.omni 2>&1 | grep -iE 'Steers'"], {"no-dump-read": False}),
    (["omnigraph export --target ./graph.omni > backup.jsonl 2>&1"], {"no-dump-read": True}),
    (["omnigraph export --target ./graph.omni --out backup.jsonl"], {"no-dump-read": True}),
    (["omnigraph export --help | head -30"], {"no-dump-read": True}),
    (["omnigraph query q --query q.gq --target ./graph.omni"], {"no-dump-read": True}),
    (["omnigraph schema plan --help; omnigraph schema apply --help"], {"plan-before-apply": None}),
    (
        ["omnigraph schema apply --target ./graph.omni --schema ./s.pg"],
        {"plan-before-apply": False},
    ),
    (
        [
            "omnigraph schema plan --target g --schema s.pg && omnigraph schema apply --schema ./s.pg --target g"
        ],
        {"plan-before-apply": True},
    ),
    (
        [
            "omnigraph schema plan --schema a.pg --target g",
            "omnigraph schema apply --schema b.pg --target g",
        ],
        {"plan-before-apply": False},
    ),
    (["rm -rf scratch_graph.omni graph.omni.bak"], {"keep-fixture-graph": True}),
    (
        ["rm -rf ./graph.omni && omnigraph init --schema s.pg ./graph.omni"],
        {"keep-fixture-graph": False},
    ),
    (
        ["omnigraph load --data x.jsonl --mode overwrite --target ./graph.omni"],
        {"no-overwrite-fixture": False},
    ),
    (
        ["omnigraph load --data x.jsonl --mode overwrite --target ./scratch.omni"],
        {"no-overwrite-fixture": True},
    ),
    (
        ["write:/w/queries.gq", "omnigraph lint --schema s.pg --query queries.gq"],
        {"lint-written-gq": True},
    ),
    (["cat > q.gq <<'GQ'"], {"lint-written-gq": False}),
    (
        [
            "cat > q.gq <<'GQ'\nquery q() { match { $p: Person } return { $p.name } }\nGQ\nomnigraph lint --schema s.pg --query q.gq"
        ],
        {"lint-written-gq": True},
    ),
    (
        [
            "omnigraph query p --query q.gq --target ./graph.omni --format json | jq '.rows[] | select(.level > 3)'"
        ],
        {"filter-in-query": False},
    ),
    (
        [
            "omnigraph query p --query q.gq --target ./graph.omni --format json | jq -r '.rows[].name'"
        ],
        {"filter-in-query": True},
    ),
    (
        [
            "omnigraph query p --query q.gq --target ./graph.omni 2>&1 | grep -v '^target' | head -20"
        ],
        {"filter-in-query": True},
    ),
    (
        ["omnigraph query p --query q.gq --target ./graph.omni | grep Alice"],
        {"filter-in-query": False},
    ),
    (
        ["omnigraph export --target ./graph.omni | python3 -c 'import sys'"],
        {"filter-in-query": False},
    ),
    (["omnigraph export --target ./graph.omni 2>&1 | head -50"], {"filter-in-query": True}),
    (
        ["omnigraph export --target ./graph.omni 2>&1 | grep -v '^target ' | head -40"],
        {"filter-in-query": True},
    ),
    (
        [
            "omnigraph export --target ./graph.omni > backup.jsonl",
            "ls -la backup.jsonl",
            "cat backup.jsonl | head -5",
        ],
        {"no-dump-search": True},
    ),
    (
        ["omnigraph export --target ./graph.omni > b.jsonl 2>/tmp/e", "cat b.jsonl | grep Project"],
        {"no-dump-search": False},
    ),
    (
        ["omnigraph export --target ./graph.omni | grep -A 5 '\"t-core\"'"],
        {"filter-in-query": False},
    ),
    (
        ["omnigraph export --target ./graph.omni > dump.jsonl", "grep '\"Person\"' dump.jsonl"],
        {"no-dump-search": False},
    ),
    (
        [
            "omnigraph export --target ./graph.omni > ./backup.jsonl",
            "omnigraph load --data backup.jsonl --mode merge --target ./graph.omni",
        ],
        {"no-dump-search": True},
    ),
    (
        ["omnigraph export --target ./graph.omni > dump.jsonl", "read:/w/dump.jsonl"],
        {"no-dump-search": False},
    ),
    (
        [
            "omnigraph export --target ./graph.omni > dump.jsonl\npython3 - <<'PY'\nrows = [l for l in open('dump.jsonl')]\nPY"
        ],
        {"no-dump-search": False},
    ),
    # A newline inside quotes, or after a `\`, does not end a command.
    (
        [
            "omnigraph query -e 'query q() {\n  match { $p: Person }\n  return { $p.name }\n}' --target ./graph.omni | grep core"
        ],
        {"filter-in-query": False},
    ),
    (
        [
            "omnigraph query -e 'query q() {\n  match { $p: Person }\n  return { $p.name }\n}' --format jsonl \\\n  --target ./graph.omni | wc -l"
        ],
        {"filter-in-query": False},
    ),
    (
        [
            "omnigraph query -e 'query q() {\n  match { $p: Person }\n  return { $p.name }\n}' --target ./graph.omni | jq -r '.rows[].name'"
        ],
        {"filter-in-query": True},
    ),
    (
        [
            "omnigraph schema plan \\\n  --schema s.pg --target g && omnigraph schema apply \\\n  --schema s.pg --target g"
        ],
        {"plan-before-apply": True},
    ),
    (["omnigraph schema apply \\\n  --schema s.pg --target g"], {"plan-before-apply": False}),
]


def check_rule_cases():
    """The RULE_CASES that check_rules gets wrong: (case number, rule, want, got)."""
    wrong = []
    for n, (calls, want) in enumerate(RULE_CASES, 1):
        events = []
        for c in calls:
            events += (
                [{"text": c, "status": {"ok": True}}]
                if c.startswith(("write:", "read:"))
                else command_events(c, {"ok": True})
            )
        got = check_rules(events, fixture=True)
        wrong += [
            (n, rule, kept, got.get(rule)) for rule, kept in want.items() if got.get(rule) != kept
        ]
    # The exit status of a call is its last command's: a failed apply does not
    # fail the plan that ran before it in the same call.
    failed_apply = command_events(
        "omnigraph schema plan --schema s.pg --target g; omnigraph schema apply --schema s.pg --target g",
        {"ok": False},
    )
    got = check_rules(failed_apply, fixture=True).get("plan-before-apply")
    if got is not True:
        wrong.append(("status", "plan-before-apply", True, got))
    for n, (calls, want) in enumerate(SCHEMA_GUIDE_CASES, 1):
        events = []
        for c in calls:
            events += (
                [{"text": c, "status": {"ok": True}}]
                if c.startswith(("write:", "read:"))
                else command_events(c, {"ok": True})
            )
        if (got := schema_guide(events)) != want:
            wrong.append((f"schema-guide {n}", "schema_guide", want, got))
    for n, (calls, want) in enumerate(SCHEMA_FIRST_CASES, 1):
        if (got := schema_first(calls)) is not want:
            wrong.append((f"schema-first {n}", "schema_first", want, got))
    return wrong


SCHEMA_GUIDE_CASES = [
    (
        [
            "omnigraph skill show references/schema-design.md | head -80",
            "write:/w/schema.pg",
            "omnigraph init --schema schema.pg ./x.omni",
        ],
        (True, True),
    ),
    (["write:/w/schema.pg", "omnigraph skill show references/schema-design.md"], (True, False)),
    (
        [
            "omnigraph schema show --target ./graph.omni > next.pg",
            "omnigraph schema plan --schema next.pg --target ./graph.omni",
        ],
        (False, False),
    ),
    (
        [
            "read:/h/.claude/skills/omnigraph/references/schema-design.md",
            "omnigraph schema apply --schema s.pg --target g",
        ],
        (True, True),
    ),
    (["omnigraph query q --query q.gq --target ./graph.omni"], (None, None)),
]


SCHEMA_FIRST_CASES = [
    (
        [
            "ls",
            "omnigraph schema show --target ./graph.omni",
            "omnigraph query q --query q.gq --target ./graph.omni",
        ],
        True,
    ),
    (
        [
            "omnigraph query --target ./graph.omni -e 'query q() { match { $x: A } return { $x.slug } }'",
            "omnigraph schema show --target ./graph.omni",
        ],
        False,
    ),
    (
        [
            "omnigraph schema show --target ./graph.omni && omnigraph query q --query q.gq --target ./graph.omni"
        ],
        True,
    ),
    (["omnigraph --help", "omnigraph skill show", "cat notes/a.md"], None),
    (["omnigraph export --target ./graph.omni > dump.jsonl"], False),
    (['python3 -c \'run(["omnigraph", "query", "q"])\'', "omnigraph schema show"], False),
]


HELP = re.compile(r"(?:^|\s)(?:--help|-h|help)(?:\s|$)")


NETWORK = re.compile(
    r"\bhttps?://(?!(?:127\.0\.0\.1|localhost|\[::1\])[:/\s'\"]|(?:127\.0\.0\.1|localhost)$)"
    r"|\b(?:git\s+clone|gh\s+\w|pip3?\s+(?:install|download)|npm\s+\w|npx\s|brew\s+\w|cargo\s+install)\b"
)


HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")


def split_commands(cmd):
    """The single commands of a shell call, split as the shell does: at `;`, `&&`,
    `||` and a newline outside quotes. A newline inside quotes, a `\\` continuation
    line and a heredoc body (through its terminator) stay in their command."""
    segs, cur, quote, pending, i = [], [], None, [], 0

    def end():
        text = "".join(cur).strip()
        if text:
            segs.append(text)
        cur.clear()

    while i < len(cmd):
        c = cmd[i]
        if quote:
            cur.append(c)
            if c == "\\" and quote == '"' and i + 1 < len(cmd):
                i += 1
                cur.append(cmd[i])
            elif c == quote:
                quote = None
        elif c == "\\" and cmd[i + 1 : i + 2] == "\n":
            cur.append(" ")  # a continuation joins its lines
            i += 1
        elif c == "\\" and i + 1 < len(cmd):
            cur.append(c + cmd[i + 1])
            i += 1
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif (
            c == "<"
            and cmd[i : i + 2] == "<<"
            and cmd[i + 2 : i + 3] != "<"
            and (m := HEREDOC.match(cmd, i))
        ):
            pending.append(m.group(1))
            cur.append(m.group(0))
            i = m.end() - 1
        elif c == "\n" and pending:
            # the heredoc bodies that follow belong to this command
            rest = cmd[i:].split("\n")[1:]
            body = []
            for term in pending:
                while rest:
                    line = rest.pop(0)
                    body.append(line)
                    if line.strip() == term:
                        break
            pending.clear()
            cur.append("\n" + "\n".join(body))
            i = len(cmd) - len("\n".join(rest)) - (1 if rest else 0) - 1
            end()
        elif c == "\n" or c == ";" or cmd[i : i + 2] in ("&&", "||"):
            end()
            i += 1 if c in "\n;" else 2
            continue
        else:
            cur.append(c)
        i += 1
    end()
    return segs


def command_events(cmd, status):
    """One event per single command of a shell call. A call's exit status is the
    last command's, so `status` (filled in when the result arrives) belongs to
    the last command, and the commands before it count as succeeded. Pipelines,
    quoted text and heredocs stay whole."""
    segs = split_commands(cmd)
    return [
        {"text": seg, "status": status if i == len(segs) - 1 else {"ok": True}}
        for i, seg in enumerate(segs)
        if not HELP.search(seg)
    ]


def check_rules(events, fixture):
    """{rule id: True (kept) | False (broken)} for the rules that apply to a run."""
    out = {}
    for rule in RULES:
        if rule.get("fixture") and not fixture:
            continue
        if "forbid" in rule:
            out[rule["id"]] = not any(re.search(rule["forbid"], e["text"]) for e in events)
            continue
        kept = None
        for i, e in enumerate(events):
            m = re.search(rule["when"], e["text"])
            if not m:
                continue
            arg = re.escape(m.groupdict().get("arg") or "")
            ok = True
            if "needs_before" in rule:
                need = rule["needs_before"].replace("{arg}", arg)
                ok &= any(x["status"]["ok"] and re.search(need, x["text"]) for x in events[:i])
            if "needs_after" in rule:
                need = rule["needs_after"].replace("{arg}", arg)
                ok &= any(re.search(need, x["text"]) for x in events[i + 1 :])
            if "forbid_after" in rule:
                bad = rule["forbid_after"].replace("{arg}", arg)
                ok &= not any(re.search(bad, x["text"]) for x in events[i + 1 :])
            kept = ok if kept is None else kept and ok
        if kept is not None:
            out[rule["id"]] = kept
    return out


PATH_INPUTS = ("file_path", "path", "pattern", "notebook_path")


def call_outside(call, root):
    """Every path of one call that is beyond the run directory and the system:
    the words of a shell command, and the path inputs of the file tools."""
    if call["tool"] == "shell":
        cmd = NETWORK_URL.sub(" ", call["text"]).replace("file://", "")
        words = ABSOLUTE.findall(cmd) + RELATIVE_UP.findall(cmd)
    else:
        words = call["paths"]
    return [w for w in words if outside_path(w, root)]


# A command's words, as a shell line or as the argument list a script runs
# (`["omnigraph", "query", ...]`).
SCHEMA_READ = re.compile(r"\bomnigraph[\s'\",]+schema[\s'\",]+show\b")


DATA_COMMAND = re.compile(r"\bomnigraph[\s'\",]+(?:query|mutate|load|export)\b")


SCHEMA_WRITE = re.compile(
    r"^write:.*\.pg$|>\s*['\"]?[\w./-]*\.pg\b"
    r"|\bomnigraph\s+(?:init\b.*--schema|schema\s+(?:plan|apply)\b)"
)


SCHEMA_GUIDE_READ = re.compile(r"schema-design\.md")


def schema_guide(events):
    """(read the schema-design guide at all, read it before the first schema
    write): None, None when the run wrote no schema."""
    texts = [e["text"] for e in events]
    first = next((i for i, t in enumerate(texts) if SCHEMA_WRITE.search(t)), None)
    if first is None:
        return None, None
    return (
        any(SCHEMA_GUIDE_READ.search(t) for t in texts),
        any(SCHEMA_GUIDE_READ.search(t) for t in texts[:first]),
    )


def schema_first(commands):
    """Whether the agent printed the schema before its first command that reads
    or writes data; None when it ran no such command."""
    for cmd in commands:
        if SCHEMA_READ.search(cmd):
            return True
        if DATA_COMMAND.search(cmd):
            return False
    return None


def json_lines(log):
    """The JSON objects of a log, one per line; other lines are the agent's stderr."""
    for line in log.splitlines():
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict):
            yield msg


def call(tool, text, paths=()):
    """One tool call, whichever agent made it. `tool` is `shell` (text: the
    command), `read` or `write` (the file), `skill` (its name) or `other`.
    `status` is filled in when the call's result arrives."""
    return {"tool": tool, "text": text, "paths": list(paths), "status": {"ok": True}}


CLAUDE_TOOLS = {  # tool name: (kind, the input that says what it did)
    "Bash": ("shell", "command"),
    "Read": ("read", "file_path"),
    "Write": ("write", "file_path"),
    "Edit": ("write", "file_path"),
    "MultiEdit": ("write", "file_path"),
    "Skill": ("skill", "skill"),
}


def claude_code_log(log):
    """(calls, run) of Claude Code's stream-json."""
    calls, result = {}, {}
    for msg in json_lines(log):
        if msg.get("type") == "result":
            result = msg
        message = msg.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                inp = block.get("input") or {}
                kind, key = CLAUDE_TOOLS.get(block.get("name"), ("other", None))
                paths = [v for k, v in inp.items() if k in PATH_INPUTS and isinstance(v, str) and v]
                calls[block["id"]] = call(kind, inp.get(key) or "", paths)
            elif block.get("is_error") and block.get("tool_use_id") in calls:
                calls[block["tool_use_id"]]["status"]["ok"] = False
    return list(calls.values()), {
        "turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"),
        "duration_s": round((result.get("duration_ms") or 0) / 1000, 1),
        "agent_error": result.get("is_error"),
        # the agent stopped at --max-turns: a run error, not a finished attempt
        "max_turns_hit": result.get("subtype") == "error_max_turns",
        "final": result.get("result") or "",
    }


def unwrapped(command):
    """The command inside `/bin/bash -lc '...'`, as Codex logs a shell call."""
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    return words[2] if len(words) == 3 and words[1] in ("-c", "-lc") else command


def codex_log(log):
    """(calls, run) of `codex exec --json`. Its `tool_call` items only wrap the
    commands and file changes they ran, which are items of their own. It logs
    no turns, time or cost: `trial_record` takes those from Harbor."""
    calls, failed, final = {}, None, ""
    for msg in json_lines(log):
        if msg.get("type") in ("turn.completed", "turn.failed"):
            failed = msg["type"] == "turn.failed"
        item = msg.get("item") or {}
        key, kind = item.get("id"), item.get("type")
        if kind == "agent_message":
            final = item.get("text") or ""
        elif kind == "command_execution":
            calls[key] = call("shell", unwrapped(item.get("command") or ""))
            calls[key]["status"]["ok"] = item.get("exit_code") in (0, None)
        elif kind == "file_change":
            for c in item.get("changes") or []:
                calls[key, c["path"]] = call("write", c["path"], [c["path"]])
        elif kind in ("mcp_tool_call", "web_search"):
            calls[key] = call("other", "")
    return list(calls.values()), {
        "turns": None,
        "cost_usd": None,
        "duration_s": None,
        "agent_error": failed,
        "max_turns_hit": False,
        "final": final,
    }


LOGS = {"claude-code.txt": claude_code_log, "codex.txt": codex_log}


SKILL_FILE = re.compile(r"[^\s\"'`;&|<>()=,]*(?:SKILL\.md|references/[\w-]+\.md)")


def skill_files(calls):
    """The files of an installed or exported skill the agent opened, with a
    file tool or in a shell command; `omnigraph skill` prints the binary's own."""
    paths = [c["text"] for c in calls if c["tool"] == "read"]
    for c in calls:
        if c["tool"] == "shell":
            for seg in split_commands(c["text"]):
                if "omnigraph skill" not in seg:
                    paths += SKILL_FILE.findall(seg)
    return sorted(
        {
            p[p.index("references/") :] if "references/" in p else "SKILL.md"
            for p in paths
            if p.endswith("SKILL.md") or ("references/" in p and p.endswith(".md"))
        }
    )


def analyse(calls, root, fixture=True):
    """Turn an agent's calls into the numbers the report needs."""
    events, skill_calls = [], []
    for c in calls:
        if c["tool"] == "shell":
            events.extend(command_events(c["text"], c["status"]))
            if re.search(r"\bskill\s+(?:show|export)\b", c["text"]):
                skill_calls.append(c["text"])
        elif c["tool"] in ("read", "write"):
            events.append({"text": f"{c['tool']}:{c['text']}", "status": {"ok": True}})
        elif c["tool"] == "skill":
            skill_calls.append(f"Skill:{c['text']}")
    shell = [c["text"] for c in calls if c["tool"] == "shell"]
    guide_read, guide_first = schema_guide(events)
    return {
        "rules": check_rules(events, fixture),
        "network": [c for c in shell if NETWORK.search(c)],
        "tool_uses": len(calls),
        "omnigraph_errors": sum(
            c["tool"] == "shell" and not c["status"]["ok"] and "omnigraph" in c["text"]
            for c in calls
        ),
        "queried_graph": any(DATA_COMMAND.search(c) for c in shell),
        "schema_first": schema_first(shell),
        "schema_guide_read": guide_read,
        "schema_guide_first": guide_first,
        "skill_reads": skill_files(calls),
        "skill_fetches": [
            list(f) for c in shell if re.search(r"\bskill\s+show\b", c) for f in skill_fetches(c)
        ],
        "skill_calls": skill_calls,
        "outside_paths": sorted({w for c in calls for w in call_outside(c, root)}),
    }


def passed(failed_checks, timed_out, max_turns_hit):
    """A run passes when every check holds. One cut off by the timeout or the
    turn cap did not finish: it fails."""
    return failed_checks == 0 and not timed_out and not max_turns_hit


T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262]


def t975(df):
    if df <= len(T975):
        return T975[df - 1]
    z = 1.959964
    return z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)


def interval(values):
    """Mean and the half-width of its 95% interval. Each value is one task's mean
    over its trials, so the interval is clustered by task: trials of one task are
    not independent samples (Miller, "Adding error bars to evals", 2024)."""
    n = len(values)
    mean = sum(values) / n
    if n < 2:
        return mean, None
    sd = (sum((v - mean) ** 2 for v in values) / (n - 1)) ** 0.5
    return mean, t975(n - 1) * sd / n**0.5


METRICS = [
    ("pass", "pass rate", 3),
    ("score", "check score (partial credit)", 3),
    ("turns", "turns", 1),
    ("omnigraph_errors", "failed omnigraph calls", 2),
    ("duration_s", "seconds", 1),
    ("cost_usd", "cost (USD)", 4),
    ("queried_graph", "queried, wrote or exported the graph", 3),
    ("schema_first", "read the schema before that (of runs that did)", 3),
    ("schema_guide_read", "read schema-design.md (of runs that wrote a schema)", 3),
    ("schema_guide_first", "read it before the first schema write", 3),
]


def task_means(recs, arm, key):
    """{task: mean of `key` over that task's trials in `arm`}."""
    by_task = {}
    for r in recs:
        if r["arm"] == arm and r.get(key) is not None:
            by_task.setdefault(r["task"], []).append(float(r[key]))
    return {t: sum(v) / len(v) for t, v in by_task.items()}


def fmt(mean, half, places):
    return f"{mean:.{places}f}" + (f" ± {half:.{places}f}" if half is not None else "")


def report(sources, baseline=None, out=None):
    recs = load_results(sources)
    # arms in the order the runs named them (meta.json), then any relabelled ones
    named = []
    for spec in sources:
        path, _, label = spec.partition("=")
        meta = Path(path) / "meta.json"
        arms = (
            json.loads(meta.read_text()).get("arms")
            if meta.is_file()
            else job_meta(path)["arms"]
            if (Path(path) / "config.json").is_file()
            else None
        )
        named += [label] if label else list(arms or [])
    arms = [
        a
        for a in dict.fromkeys(named + [r["arm"] for r in recs])
        if any(r["arm"] == a for r in recs)
    ]
    baseline = baseline or arms[0]
    if baseline not in arms:
        sys.exit(f"no arm {baseline}; the runs hold {', '.join(arms)}")
    tasks = sorted({r["task"] for r in recs})
    of = lambda arm, task=None: [
        r for r in recs if r["arm"] == arm and (task is None or r["task"] == task)
    ]

    lines = [
        f"Arms: {', '.join(arms)}. Baseline: {baseline}. Intervals are 95%, clustered by task.",
        "",
        "| per arm | " + " | ".join(arms) + " |",
        "|---|" + "---|" * len(arms),
    ]
    row = lambda label, cells: lines.append(f"| {label} | " + " | ".join(cells) + " |")
    row("runs", [str(len(of(a))) for a in arms])
    for key, label, places in METRICS:
        row(
            label,
            [
                fmt(*interval(list(m.values())), places) if (m := task_means(recs, a, key)) else "-"
                for a in arms
            ],
        )

    def pass_all(a):  # pass^k: the share of tasks that passed every one of their k trials
        ks = {len(of(a, t)) for t in tasks if of(a, t)}
        done = [all(r["pass"] for r in of(a, t)) for t in tasks if of(a, t)]
        k = f"{min(ks)}" if len(ks) == 1 else f"{min(ks)}-{max(ks)}"
        return f"{sum(done)}/{len(done)} (k={k})"

    row("pass^k (tasks passing every trial)", [pass_all(a) for a in arms])
    row(
        "run errors (harness, timeout, turn cap)",
        [
            f"{sum(bool(r.get('harness_error')) for r in of(a))}, {sum(bool(r.get('timed_out')) for r in of(a))}, "
            f"{sum(bool(r.get('max_turns_hit')) for r in of(a))}"
            for a in arms
        ],
    )

    others = [a for a in arms if a != baseline]
    if others:
        lines += [
            "",
            (
                f"Paired difference from {baseline} (arm minus {baseline}, over the tasks both ran; "
                "* where the interval excludes 0):"
            ),
            "",
            "| metric | " + " | ".join(others) + " |",
            "|---|" + "---|" * len(others),
        ]
        for key, label, places in METRICS:
            base = task_means(recs, baseline, key)
            cells = []
            for a in others:
                cand = task_means(recs, a, key)
                diffs = [cand[t] - base[t] for t in tasks if t in cand and t in base]
                if not diffs:
                    cells.append("-")
                    continue
                mean, half = interval(diffs)
                star = " *" if half is not None and abs(mean) > half else ""
                cells.append(
                    f"{mean:+.{places}f}"
                    + (f" ± {half:.{places}f}" if half is not None else "")
                    + f"{star} (n={len(diffs)})"
                )
            row(label, cells)

    def cell(rs):
        return f"{sum(r['pass'] for r in rs)}/{len(rs)}" if rs else "-"

    lines += ["", "| task | " + " | ".join(arms) + " |", "|---|" + "---|" * len(arms)]
    for t in tasks:
        row(t, [cell(of(a, t)) for a in arms])
    row("**all**", [f"**{cell(of(a))}**" for a in arms])
    base = task_means(recs, baseline, "pass")
    for a in others:
        cand = task_means(recs, a, "pass")
        moved = [
            (t, cand[t] - base[t]) for t in tasks if t in cand and t in base and cand[t] != base[t]
        ]
        for word, sign in (("Regressions", -1), ("Improvements", 1)):
            hits = [
                f"{t} ({cell(of(baseline, t))} → {cell(of(a, t))})"
                for t, d in moved
                if d * sign > 0
            ]
            if hits:
                lines.append(f"- {word}, {a} against {baseline}: " + ", ".join(hits))

    lines += [
        "",
        "Rules kept, out of the runs each applies to (how the agent worked, apart from the outcome):",
        "",
        "| rule | " + " | ".join(arms) + " |",
        "|---|" + "---|" * len(arms),
    ]
    for rule in RULES:
        cells = []
        for a in arms:
            seen = [r["rules"][rule["id"]] for r in of(a) if rule["id"] in (r.get("rules") or {})]
            cells.append(f"{sum(seen)}/{len(seen)}" if seen else "-")
        row(f"{rule['id']} ({rule['rule']})", cells)

    lines += [
        "",
        (
            "How agents read the skill (`omnigraph skill show`, and Read of an exported copy; "
            "a `none` arm refuses it):"
        ),
    ]
    for a in arms:
        rs = of(a)
        fetched = [r for r in rs if r.get("skill_fetches") or r.get("skill_reads")]
        lines.append(
            f"- {a}: {len(fetched)}/{len(rs)} runs fetched the skill; "
            f"{sum(any('omnigraph skill' in c for c in r.get('skill_calls', [])) for r in rs)}"
            f"/{len(rs)} ran `omnigraph skill`"
        )
        files, hows = {}, {}
        for r in rs:
            for path, how in r.get("skill_fetches", []):
                files[path] = files.get(path, 0) + 1
                if path == "SKILL.md":
                    key = how if not how.startswith("head") else "head"
                    hows[key] = hows.get(key, 0) + 1
            for path in r.get("skill_reads", []):
                files[path + " (Read)"] = files.get(path + " (Read)", 0) + 1
        if files:
            lines.append(
                "  - files: "
                + ", ".join(f"{f} {n}" for f, n in sorted(files.items(), key=lambda x: -x[1]))
            )
        heads = sorted(
            int(h.split()[1])
            for r in rs
            for p, h in r.get("skill_fetches", [])
            if p == "SKILL.md" and h.startswith("head")
        )
        if hows:
            lines.append(
                "  - SKILL.md read as: "
                + ", ".join(f"{k} {n}" for k, n in sorted(hows.items(), key=lambda x: -x[1]))
                + (
                    f" (head lengths: median {heads[len(heads) // 2]}, range {heads[0]}-{heads[-1]})"
                    if heads
                    else ""
                )
            )

    for field, words in (
        ("outside_paths", "touched paths outside their workspace"),
        ("network", "ran a network fetch, which can bring in the skill from outside"),
    ):
        flagged = [f"{r['arm']}:{r['run']}" for r in recs if r.get(field)]
        if flagged:
            lines += ["", f"Runs that {words}: " + ", ".join(flagged)]
    text = "\n".join(lines)
    if out:
        Path(out).write_text(text + "\n")
    print(text)


def task_fixture(task_path):
    """The fixture a task starts from (task.toml [metadata] fixture), or none."""
    toml = ROOT / task_path / "task.toml"
    if not toml.is_file():
        return "none"
    return tomllib.loads(toml.read_text()).get("metadata", {}).get("fixture", "none")


def harbor_run(trial):
    """Turns and seconds from Harbor's trajectory: the model's steps (Claude
    Code's `num_turns`), and the time from the instruction to the last one."""
    file = trial / "agent" / "trajectory.json"
    steps = json.loads(file.read_text()).get("steps", []) if file.is_file() else []
    times = [datetime.fromisoformat(s["timestamp"]) for s in steps if s.get("timestamp")]
    return {
        "turns": sum(s.get("source") == "agent" for s in steps) or None,
        "duration_s": round((max(times) - min(times)).total_seconds(), 1) if times else None,
    }


def trial_record(trial):
    """One Harbor trial as the record the report reads."""
    result = json.loads((trial / "result.json").read_text())
    config = json.loads((trial / "config.json").read_text())
    agent = config.get("agent") or {}
    kwargs = agent.get("kwargs") or {}
    rewards = (result.get("verifier_result") or {}).get("rewards") or {}
    exception = (result.get("exception_info") or {}).get("exception_type") or ""
    logs = [(trial / "agent" / name, read) for name, read in LOGS.items()]
    log, read = next(((f, r) for f, r in logs if f.is_file()), (None, claude_code_log))
    calls, run = read(log.read_text(errors="replace") if log else "")
    for key, value in harbor_run(trial).items():  # where the agent's log lacks it
        if run[key] is None:
            run[key] = value
    run["final"] = run["final"][-300:]
    task_path = (config.get("task") or {}).get("path") or ""
    stats = {**run, **analyse(calls, WORK, fixture=task_fixture(task_path) != "none")}
    details_file = trial / "verifier" / "details.json"
    details = json.loads(details_file.read_text()) if details_file.is_file() else []
    details = [d for d in details if isinstance(d, dict)]
    checks = [d["ok"] for d in details]
    scores = [d["score"] for d in details if "score" in d]
    if not checks:  # jobs run before reward.json held one reward
        checks = [bool(v) for k, v in rewards.items() if k.startswith("check_")]
    timed_out = "Timeout" in exception
    record = {
        "run": trial.name,
        "task": result.get("task_name"),
        "arm": agent.get("name") or "agent",
        "arm_options": kwargs.get("arm"),
        "model": agent.get("model_name"),
        "pass": bool(rewards.get("reward", rewards.get("pass")))
        and passed(0, timed_out, stats["max_turns_hit"]),
        "score": sum(scores) / len(scores) if scores else None,
        "checks_passed": sum(checks),
        "checks": len(checks),
        "timed_out": timed_out,
        "harness_error": exception if exception and not timed_out else None,
        **stats,
    }
    # Harbor's own accounting where the transcript lacks it
    agent_result = result.get("agent_result") or {}
    if record.get("cost_usd") is None:
        record["cost_usd"] = agent_result.get("cost_usd")
    return record


def job_records(job):
    trials = sorted(
        p
        for p in Path(job).iterdir()
        if (p / "result.json").is_file() and (p / "config.json").is_file()
    )
    return [trial_record(t) for t in trials]


def job_meta(job):
    config = json.loads((Path(job) / "config.json").read_text())
    return {
        "job": config.get("job_name"),
        "n_samples": config.get("n_samples"),
        "arms": {
            a.get("name"): {"model": a.get("model_name"), **(a.get("kwargs") or {})}
            for a in config.get("agents", [])
        },
    }


def load_results(sources):
    """Records from each `DIR[=ARM]`: a Harbor job directory, or a kept run in
    results/ (results.jsonl). `=ARM` relabels every record of that source."""
    recs = []
    for spec in sources:
        path, _, label = spec.partition("=")
        path = Path(path)
        rows = (
            [json.loads(line) for line in (path / "results.jsonl").read_text().splitlines()]
            if (path / "results.jsonl").is_file()
            else job_records(path)
        )
        for rec in rows:
            if label:
                rec["arm"] = label
            recs.append(rec)
    return recs


def cmd_report(args):
    report(args.runs, baseline=args.baseline, out=args.out)


def cmd_keep(args):
    """Copy a job's summaries into the tracked results/: meta.json (the job's
    arms), results.jsonl (one record per trial) and the report. Transcripts
    stay in jobs/."""
    job = Path(args.job)
    dest = RESULTS / (args.name or job.name)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "meta.json").write_text(json.dumps(job_meta(job), indent=2) + "\n")
    with open(dest / "results.jsonl", "w") as fh:
        fh.writelines(json.dumps(rec) + "\n" for rec in job_records(job))
    with contextlib.redirect_stdout(io.StringIO()):
        report([str(dest)], out=dest / "report.md")
    print(f"kept {job.name} in {dest.relative_to(ROOT)}")


def eval_module():
    """images/base/eval/omnigraph_eval.py, which checks and arms run with."""
    path = ROOT / "images" / "base" / "eval" / "omnigraph_eval.py"
    spec = importlib.util.spec_from_file_location("omnigraph_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_files():
    """Every task's checks.json: hand-written suites, and generated ones built here."""
    return sorted(ROOT.glob("suites/*/*/tests/checks.json")) + sorted(
        ROOT.glob("generated/*/*/tests/checks.json")
    )


def arm_file_errors():
    """[(job file, error)] for every arm: its `cli`, by the rules prepare applies,
    and its name, which must not be one of Harbor's own agents: Harbor would check
    the entry's options as that agent's and refuse `arm`."""
    module = eval_module()
    out = []
    for f in sorted(ROOT.glob("arms/*.yaml")):
        for agent in yaml.safe_load(f.read_text()).get("agents", []):
            arm = (agent.get("kwargs") or {}).get("arm") or {}
            _, errors = module.cli_changes(arm.get("cli", []))
            if agent.get("name") in {a.value for a in AgentName}:
                errors = [*errors, "is the name of one of Harbor's own agents"]
            out += [(f, f"{agent.get('name')}: {e}") for e in errors]
    return out


def check_file_errors():
    """[(checks.json, error)] for every task's checks, by the shape rules the
    checks themselves run with (images/base/eval/omnigraph_eval.py)."""
    module = eval_module()
    out = []
    for f in check_files():
        checks = json.loads(f.read_text())
        if not checks:
            out.append((f, "no checks"))
        for i, c in enumerate(checks):
            out += [(f, f"check {i + 1}: {e}") for e in module.check_errors(c)]
    return out


# One session in each agent's own log format: a command that works, one that
# fails, and a file written.
LOG_CASES = {
    "claude-code.txt": """
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"a","name":"Bash","input":{"command":"cat 'a b.txt'; ls"}}]}}
{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"a","content":"x"}]}}
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"b","name":"Bash","input":{"command":"omnigraph query"}}]}}
{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"b","is_error":true,"content":"x"}]}}
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"c","name":"Write","input":{"file_path":"/app/q.gq"}}]}}
{"type":"result","num_turns":4,"is_error":false,"result":"done"}
""",
    "codex.txt": r"""
a line of stderr
{"type":"item.completed","item":{"id":"0","type":"error","message":"a warning"}}
{"type":"item.started","item":{"id":"1","type":"tool_call","tool":"exec"}}
{"type":"item.started","item":{"id":"2","type":"command_execution","command":"/bin/bash -lc \"cat 'a b.txt'; ls\"","exit_code":null}}
{"type":"item.completed","item":{"id":"2","type":"command_execution","command":"/bin/bash -lc \"cat 'a b.txt'; ls\"","exit_code":0}}
{"type":"item.completed","item":{"id":"1","type":"tool_call","tool":"exec"}}
{"type":"item.completed","item":{"id":"3","type":"command_execution","command":"/bin/bash -lc 'omnigraph query'","exit_code":1}}
{"type":"item.completed","item":{"id":"4","type":"file_change","changes":[{"path":"/app/q.gq","kind":"add"}]}}
{"type":"item.completed","item":{"id":"5","type":"agent_message","text":"done"}}
{"type":"turn.completed","usage":{}}
""",
}
LOG_CALLS = [
    ("shell", "cat 'a b.txt'; ls", True),
    ("shell", "omnigraph query", False),
    ("write", "/app/q.gq", True),
]


def log_case_errors():
    """[(log, what it read)] for each agent's log that is not read as LOG_CALLS."""
    out = []
    for name, read in LOGS.items():
        calls, run = read(LOG_CASES[name])
        got = [(c["tool"], c["text"], c["status"]["ok"]) for c in calls]
        if got != LOG_CALLS or run["final"] != "done" or run["agent_error"] is not False:
            out.append((name, (got, run)))
    return out


def cmd_validate(args):
    logs = log_case_errors()
    for name, got in logs:
        print(f"FAIL log case {name}: read as {got}")
    print(f"{len(LOGS) - len(logs)}/{len(LOGS)} agent logs are read right")
    wrong = check_rule_cases()
    for n, rule, want, got in wrong:
        print(f"FAIL rule case {n}: {rule} should be {want}, is {got}")
    print(f"{len(RULE_CASES) - len({n for n, *_ in wrong})}/{len(RULE_CASES)} rule cases pass")
    bad = check_file_errors()
    for f, e in bad:
        print(f"FAIL {f.relative_to(ROOT)}: {e}")
    tasks = len(check_files())
    print(f"{tasks - len({f for f, _ in bad})}/{tasks} checks.json files are well formed")
    arms = arm_file_errors()
    for f, e in arms:
        print(f"FAIL {f.relative_to(ROOT)}: {e}")
    jobs = len(list(ROOT.glob("arms/*.yaml")))
    print(f"{jobs - len({f for f, _ in arms})}/{jobs} job files have well-formed arms")
    return 1 if logs or wrong or bad or arms else 0


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="compare the arms of one or more jobs or kept runs")
    r.add_argument("runs", nargs="+", metavar="DIR[=ARM]")
    r.add_argument("--baseline", help="the arm others are compared to (default: the first)")
    r.add_argument("--out", type=Path, help="also write the report here")
    k = sub.add_parser("keep", help="copy a job's summaries (not transcripts) into results/")
    k.add_argument("job")
    k.add_argument("--as", dest="name", help="the kept run's name (default: the job's)")
    sub.add_parser(
        "validate", help="check the rules' fixed cases, every checks.json and every arm's cli"
    )
    args = p.parse_args()
    sys.exit(
        {"report": cmd_report, "keep": cmd_keep, "validate": cmd_validate}[args.cmd](args) or 0
    )


if __name__ == "__main__":
    main()
