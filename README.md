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
| `sources.toml` | Where each generated suite comes from, pinned: a repository commit, or downloads by sha256 |
| `omnigraph_evals/suites/` | The importers that turn a source into a generated suite |
| `generated/<suite>/` | A generated suite (not committed): its tasks, `_image/` with its graphs, `source.json` with what it read |
| `fixtures/<name>/` | Graphs tasks start from: `schema.pg`, `seed.jsonl` or `seed.py`, optional `project/` files and `agents.toml` |
| `images/base/` | The image every task builds on: CLI versions, fixtures, and `eval-prepare` / `eval-check` |
| `omnigraph_evals/agent.py` | Claude Code and Codex, each set up as one arm (`OmnigraphClaudeCode`, `OmnigraphCodex`) |
| `omnigraph_evals/analyze.py` | Transcript rules, clustered statistics, reports, `keep` |
| `arms/*.yaml` | Harbor job files: the arms of one experiment |
| `results/` | Kept summaries of the runs that changes cite |

Suites so far: `skill` (40 tasks: reads, writes, loads, schemas, branches,
history, search, a served cluster, and plain questions on a graph whose names
the questions do not use). Generated from `sources.toml`: `cookbooks` (the
questions each graph in ModernRelay/omnigraph-cookbooks is built to answer) and
`bird` (BIRD's text-to-SQL questions, on its SQLite databases loaded as graphs).

## Run

The local `oracle` and `nop` checks need Docker and [uv](https://docs.astral.sh/uv/).
Claude Code experiments also need `CLAUDE_CODE_OAUTH_TOKEN` or
`ANTHROPIC_API_KEY` in the environment, and Codex ones `OPENAI_API_KEY`, or
`CODEX_FORCE_AUTH_JSON=1` to use this machine's `codex login`: Harbor copies
`~/.codex/auth.json` into each trial and deletes it after the run. Log in again
first if that login is near its expiry, since a trial that refreshes it leaves
the host's copy stale.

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

An arm is an agent entry in a job file: `omnigraph_evals.agent:OmnigraphClaudeCode`
or `:OmnigraphCodex`, a model, and an `arm`. The arm means the same for both, and
the report reads both agents' logs into the same numbers (`arms/agents.yaml` runs
one arm with each). Two differ by nature: Codex has no turn cap, so only the
task's timeout stops it, and on a ChatGPT login its cost is the API price of its
tokens, not what was charged. The `arm` option says what the agent
works with; `eval-prepare` sets it up inside the trial before the agent starts:

| key | values |
|---|---|
| `omnigraph` | the build: a release tag (default `v0.18.1`), a nightly `edge-…` tag, `ci:<commit>` (CI's Linux build of that commit), or a host directory with Linux `omnigraph` and `omnigraph-server` builds |
| `skill` | `none` (refused; the binary's copy blanked), `builtin`, or a host directory holding a skill |
| `cli` | CLI changes simulated as output rules around the binary: names from `CHANGES` (`hint`, `help`, `exportnote`, `schemaguide`), or `{name, rules}` |
| `agents`, `global` | onboarding's project `AGENTS.md` and the agent's global instructions file, cut from the arm's own onboarding guide and filled with the fixture's `agents.toml` |
| `installed` | the skill installed where the agent loads skills |

The default applies to `oracle`, `nop` and arms that omit `omnigraph`.

### Builds

`omnigraph_evals/builds.py` fetches a build the image lacks on the host, checks
it, caches it in `~/.cache/omnigraph-evals/builds`, and the agent class uploads
it into the trial. A release comes from its GitHub release and is checked
against the release's `.sha256`, so a published tag needs no image rebuild;
the image's own releases (`OMNIGRAPH_VERSIONS` in its Dockerfile) only save the
download. `ci:<commit>` is the `bench-binaries-<sha>` artifact of
ModernRelay/omnigraph's bench-binaries workflow, fetched with `gh` and checked
against its digest: it exists for pushes to `main`, `bench/**` branches and `v*`
tags, and for pull requests labelled `benchmark`, about 55 minutes after the
push, for 90 days, arm64 only. To test a change before CI builds it, build
Linux binaries yourself and pass their directory.

A job resolves each build once, so a moving tag such as `edge` stays the same
build for the whole job, and the name it is installed under carries its
digest (`edge-2f18e80bf9be`), which `agent/arm.json` records.

### Simulated CLI changes

A change to what the CLI prints can be tried without a build. A CLI change is
a named list of output rules; a rule says which calls it applies to (`args`, a
regex searched in the arguments joined by spaces, and `exit`, `ok` or `fail`),
which stream it edits, and one edit: `prepend` or `append` a text, skipped when
the CLI already prints it, or `sub` a regex `with` a replacement. Rules apply
in the order the arm lists its changes. The named ones are in `CHANGES` in
`images/base/eval/omnigraph_eval.py`; `hint` and `help` shipped in v0.18.1, so
on that release they change nothing. To try a new hint on a CLI that has one,
replace it:

```yaml
arm:
  omnigraph: v0.18.1
  cli:
    - name: hint-errors
      rules:
        - {when: {exit: fail}, stream: stderr,
           sub: '^hint: .*$', with: 'hint: the new wording'}
```

The rules only change text: a change to how a command behaves needs a build.
A call a rule applies to has the streams its rules edit held back until the
binary exits, so on those calls the two streams no longer interleave. Each
trial writes the arm as it ran, rules and all, to `agent/arm.json`. Checks
run the arm's binary without the rules, so the rules change what the agent
reads and never what a check reads. An arm's name lists its changes in the
order they apply, and an inline change carries a digest of its rules
(`hint-new~677ccb`), so two arms that differ only in their rules stay apart.
The CLI comparison still runs `v0.17.1` against `v0.18.0`. The help experiment
uses `v0.18.0` so only the selected arms show a start-here block in `--help`.
The `v0.18.1` CLI includes that block by default.

Arms of one job run in the same rounds, so they share the time, API load and
machine: compare arms within a job.

## Generated suites

A use case or a public benchmark becomes a suite through an importer, not by
hand: `uv run python -m omnigraph_evals.suites build <suite>` reads the
suite's table in `sources.toml`, writes `generated/<suite>/`, and builds its
image `omnigraph-evals-<suite>` on the base image (rebuild it after the base).
Each importer returns the same two things, so every generated task has the
shape of a hand-written one and runs through the same `eval-prepare` and
`eval-check`:

- **fixtures**, graphs: a schema and a seed. The cookbooks' come as they are;
  `suites/sqlite_graph.py` turns a SQLite database into one, a node type per
  table, a property per column (described by its source column), an edge per
  declared foreign key, and reads every row and edge back before a task uses it.
- **cases**, questions about one fixture: the instruction, how to write the
  answer (`answer.json`, a list of rows), the checks and a reference solution.
  A cookbook question's expected rows are its stored query's, run on the graph
  the task gave; a BIRD question's are its gold SQL's, run on the database and
  kept once each, as BIRD's evaluation compares sets.

The agent answers by any means the graph allows; the checks compare values, not
how they were found. To add a source, add a module beside `cookbooks.py` with a
`load(config)` returning `(meta, fixtures, cases)`, and a table in
`sources.toml`; a new subset of a source is a new table with the same `source`.
Run `oracle` and `nop` on it as on a hand-written suite:

```bash
uv run python -m omnigraph_evals.suites build bird
uv run harbor run -p generated/bird -a oracle -n 8
uv run harbor run -p generated/bird -a nop -n 8
uv run harbor run -c arms/use-cases.yaml
```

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
| `actual` | `gq`: a query on the graph as the agent left it; `query` + `file`: a query the agent wrote; `answer`: the agent's answer file, one row per line, or a JSON list of rows when it ends `.json`; `sh`: a command's exit status (no `expect` or `match`) |
| `expect` | `rows`: the right rows, written in the task; `gq`: a reference query on the graph as the task gave it, before the agent ran, so a question about a large graph needs no hand-copied answer and stays right when the fixture changes |
| `match` | `set` (default), `ordered`, or `contains` (at least these rows); `at_least` sets the score that passes (default 1) |

The score is F1 over rows (recall for `contains`), so a long or ranked answer
gets partial credit in the report while the reward stays 0 or 1, which pass@k
needs. Numbers match within a relative 1e-6, and a number written as text
matches the number. An answer line matches a row when it reads as the row's
values joined by spaces, ignoring case, spacing and a % sign. The full rules are in the header
of `images/base/eval/omnigraph_eval.py`, and `analyze validate` checks every
`checks.json` against them. `ops-client-team` is the example of a reference
query. Every reference solution must pass and no check may pass on an untouched
workspace: run the `oracle` and `nop` agents above.
