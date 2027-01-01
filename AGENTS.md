# AGENTS.md

Guidance for coding agents working in this repository. `CLAUDE.md` is a
symlink to this file.

This repository measures how agents do with Omnigraph, so that changes to the
CLI, its skill and its docs are decided on evidence. `README.md` is the map:
layout, how to run, what arms and reports mean.

## Rules

- **A change to a task keeps it fair.** After editing a task, fixture or the
  base image, run the `oracle` agent (every reference solution passes) and the
  `nop` agent (no check passes untouched) on what changed.
- **Checks test the outcome, not the wording.** A check that fails a correct
  answer (an extra annotation, another valid order) is a bug in the check.
- **One source for each fact.** Wrapper texts, onboarding templates and skill
  files come from the arm's own CLI and skill (images/base/eval); do not copy
  them into tasks. Rules and their fixed cases live in `omnigraph_evals/analyze.py`,
  and `analyze validate` checks them and the shape of every `checks.json`.
  Where the right answer is in the starting graph, expect a reference query's
  rows rather than copying them into the task.
- **Compare arms within a job.** Arms of one job share time, API load and
  machine; runs from different jobs differ in more than the arm.
- **Keep what a change cites.** `analyze keep jobs/<job>` copies its summaries
  into `results/` and adds a row to `results/README.md`. Transcripts stay in
  `jobs/`, which is not tracked.
- **No credentials in files.** Tokens come from the environment
  (`CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) or, for
  Codex, the host's `codex login`.

## Commands

```bash
uv sync
scripts/build-base.sh
uv run harbor run -p suites/skill -a oracle -n 8
uv run harbor run -p suites/skill -a nop -n 8
uv run python -m omnigraph_evals.analyze validate
uv run ruff check . && uv run ruff format --check .
```
