# Omnigraph evals

Evals for [Omnigraph](https://github.com/ModernRelay/omnigraph), the graph
database, run with [Harbor](https://github.com/harbor-framework/harbor). Each
trial gives an agent a job in a fresh container, then checks the outcome with
the real `omnigraph` CLI: the rows a query returns, the graph's final state, a
command's exit status. Arms vary what the agent works with (the CLI version,
how it learns the skill, the agent files onboarding writes, CLI changes not
yet made), so a change to Omnigraph is measured before it ships.

## Layout

| Path | What it holds |
|---|---|
| `suites/<suite>/<task>/` | Harbor tasks: `instruction.md`, `environment/Dockerfile`, `tests/` (checks), `solution/solve.sh` |
| `fixtures/<name>/` | Graphs tasks start from: `schema.pg`, `seed.jsonl` or `seed.py`, optional `project/` files and `agents.toml` |
| `images/base/` | The image every task builds on: CLI versions, fixtures, and `eval-prepare` / `eval-check` |
| `omnigraph_evals/agent.py` | Claude Code set up as one arm (`OmnigraphClaudeCode`) |
| `omnigraph_evals/analyze.py` | Transcript rules, clustered statistics, reports, `keep` |
| `arms/*.yaml` | Harbor job files: the arms of one experiment |
| `results/` | Kept summaries of the runs that changes cite |

Suites so far: `skill` (40 tasks: reads, writes, loads, schemas, branches,
history, search, a served cluster, and plain questions on a graph whose names
the questions do not use).

## Run

The local `oracle` and `nop` checks need Docker and [uv](https://docs.astral.sh/uv/).
Claude Code experiments also need `CLAUDE_CODE_OAUTH_TOKEN` or
`ANTHROPIC_API_KEY` in the environment.

```bash
uv sync
scripts/build-base.sh                                   # once, and after images/base or fixtures change
uv run harbor run -p suites/skill -a oracle -n 8        # every reference solution passes
uv run harbor run -p suites/skill -a nop -n 8           # no check passes on an untouched workspace
uv run harbor run -c arms/cli-help.yaml                 # an experiment
uv run python -m omnigraph_evals.analyze report jobs/cli-help
uv run python -m omnigraph_evals.analyze keep jobs/cli-help   # into results/
```

## Arms

An arm is an agent entry in a job file. Its `arm` option says what the agent
works with; `eval-prepare` sets it up inside the trial before the agent starts:

| key | values |
|---|---|
| `omnigraph` | a release installed in the base image (default `v0.18.1`), or a host directory with Linux `omnigraph` and `omnigraph-server` builds (a branch) |
| `skill` | `none` (refused; the binary's copy blanked), `builtin`, or a host directory holding a skill |
| `hint`, `help`, `exportnote`, `schemaguide` | simulated CLI changes: an error hint naming the skill, a start-here block in `--help`, a note on `export`, schema-guide pointers |
| `agents`, `global` | onboarding's project `AGENTS.md` and global `CLAUDE.md`, cut from the arm's own onboarding guide and filled with the fixture's `agents.toml` |
| `installed` | the skill installed where Claude Code loads skills |

The default applies to `oracle`, `nop` and arms that omit `omnigraph`.
The CLI comparison still runs `v0.17.1` against `v0.18.0`. The help experiment
uses `v0.18.0` so only the selected arms show a start-here block in `--help`.
The `v0.18.1` CLI includes that block by default.

Arms of one job run in the same rounds, so they share the time, API load and
machine: compare arms within a job.

## Reading a report

Every mean has a 95% interval clustered by task, arms are compared as paired
differences task by task (`*` where the interval excludes zero), and pass^k is
the share of tasks that passed every trial. The check score is the mean of
each trial's check scores, the partial credit behind a failed pass. Rules score how the agent worked,
apart from the outcome: a plan before every schema apply, lint after writing a
`.gq`, never rebuilding the given graph, selecting and counting in the query,
never reading an export of the graph (`no-dump-read`). The report also says
whether the agent queried the graph, read its schema first, and read the
skill's `references/schema-design.md` before writing a schema.

## Adding a suite or task

A task is a Harbor task folder. Its Dockerfile starts `FROM
omnigraph-evals-base:latest` and sets `EVAL_FIXTURE`; `tests/test.sh` runs
`eval-prepare` and `eval-check`, which runs `tests/checks.json` and writes
Harbor's one `reward` (1 when every check passes), with each check's outcome
and score in `details.json`.

Each check reads an `actual` result and compares it with what to `expect` by a
`match`:

| part | choices |
|---|---|
| `actual` | `gq`: a query on the graph as the agent left it; `query` + `file`: a query the agent wrote; `answer`: the agent's answer file, one row per line; `sh`: a command's exit status (no `expect` or `match`) |
| `expect` | `rows`: the right rows, written in the task; `gq`: a reference query on the graph as the task gave it, before the agent ran, so a question about a large graph needs no hand-copied answer and stays right when the fixture changes |
| `match` | `set` (default), `ordered`, or `contains` (at least these rows); `at_least` sets the score that passes (default 1) |

The score is F1 over rows (recall for `contains`), so a long or ranked answer
gets partial credit in the report while the reward stays 0 or 1, which pass@k
needs. An answer line matches a row when it reads as the row's values joined by
spaces, ignoring case, spacing and a % sign. The full rules are in the header
of `images/base/eval/omnigraph_eval.py`, and `analyze validate` checks every
`checks.json` against them. `ops-client-team` is the example of a reference
query. Every reference solution must pass and no check may pass on an untouched
workspace: run the `oracle` and `nop` agents above.
