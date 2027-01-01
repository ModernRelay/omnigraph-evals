"""The coding agents, each set up as one arm of an Omnigraph eval.

An arm says which Omnigraph CLI the agent runs and what it knows about it.
It is the `arm` keyword of an agent entry in a job file:

    agents:
      - name: help
        import_path: omnigraph_evals.agent:OmnigraphClaudeCode
        model_name: anthropic/claude-opus-5-5
        kwargs:
          arm: {omnigraph: v0.18.0, skill: builtin, cli: [hint, help]}

- `omnigraph`: the build, any of those omnigraph_evals.builds fetches: a
  release tag (`v0.18.1`, a nightly `edge-…`), `ci:<commit>`, or a host
  directory of Linux builds.
- `skill`: `none` (refused, the binary's copy blanked), `builtin`, or a host
  directory holding a skill (`SKILL.md` and `references/`).
- `cli`: CLI changes simulated as output rules around the binary, each a name
  from CHANGES in images/base/eval/omnigraph_eval.py or `{name, rules}`.
- `agents`, `global`: onboarding's project and global agent files, cut from the
  arm's own onboarding guide; `installed`: the skill installed where the agent
  loads skills.

The arm means the same for every agent: OmnigraphArm holds it, over one of
Harbor's own agents, and an agent adds only where it reads its files (`HOME`).

The container's `eval-prepare` does the work (images/base/eval), in
`configure()`, which Harbor runs on every trial; `install()` is skipped with
`skip_install`. Harbor groups its statistics by the agent's name, so the name
says the arm: `claude-code[v0.18.0,builtin,help,hint]`.
"""

import asyncio
import hashlib
import json
import shlex
from pathlib import Path
from typing import ClassVar

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions
from harbor.agents.installed.codex import Codex, CodexOptions
from pydantic import Field

from omnigraph_evals import builds

ARCH = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64"}


def arm_field():
    return Field(default_factory=dict, description="The arm: see this module's docstring.")


class OmnigraphArm:
    """The arm, mixed in before one of Harbor's installed agents."""

    # Where the agent reads its global instructions file and its skills.
    HOME: ClassVar[dict[str, str]]

    def arm_label(self) -> str:
        """The arm in a few words: build, skill, its options, then its CLI
        changes in the order they apply. An inline change carries a digest of
        its rules, so two arms with different rules under one name stay apart
        in Harbor's statistics, which group by this name."""
        arm = self.options.arm
        words = [
            Path(str(arm.get("omnigraph") or "default")).name,
            Path(str(arm.get("skill") or "builtin")).name,
        ]
        words += sorted(k for k, v in arm.items() if k not in ("omnigraph", "skill", "cli") and v)
        for c in arm.get("cli", []):
            if isinstance(c, str):
                words.append(c)
            else:
                rules = json.dumps(c.get("rules"), sort_keys=True).encode()
                words.append(f"{c.get('name', '?')}~{hashlib.sha256(rules).hexdigest()[:6]}")
        return f"{self.name()}[{','.join(words)}]"

    def to_agent_info(self):
        return super().to_agent_info().model_copy(update={"name": self.arm_label()})

    async def build(self, environment, spec) -> str:
        """The name the build `spec` is installed under in the trial, fetching
        and uploading it unless the image already holds it."""
        if builds.kind(spec) == "release":
            held = await environment.exec(f"test -x /opt/omnigraph/{shlex.quote(spec)}/omnigraph")
            if held.return_code == 0:
                return spec
        machine = (await environment.exec("uname -m")).stdout.strip()
        name, d = await asyncio.to_thread(builds.fetch, spec, ARCH.get(machine, machine))
        await environment.upload_dir(d, f"/opt/omnigraph/{name}")
        return name

    async def configure(self, environment) -> None:
        await super().configure(environment)
        arm = dict(self.options.arm)
        skill = arm.get("skill", "builtin")
        if skill not in ("none", "builtin"):
            if not (Path(skill) / "SKILL.md").is_file():
                raise ValueError(f"arm skill {skill} has no SKILL.md")
            await environment.upload_dir(Path(skill), "/opt/eval/arm-skill")
            arm["skill"] = "dir"
        if arm.get("omnigraph"):
            arm["omnigraph"] = await self.build(environment, str(arm["omnigraph"]))
        await self.exec_as_root(
            environment,
            command=f"EVAL_ARM={shlex.quote(json.dumps(arm))} "
            f"EVAL_HOME={shlex.quote(json.dumps(self.HOME))} eval-prepare",
        )


class OmnigraphClaudeCodeOptions(ClaudeCodeOptions):
    arm: dict = arm_field()


class OmnigraphClaudeCode(OmnigraphArm, ClaudeCode):
    options_model = OmnigraphClaudeCodeOptions
    # Harbor's CLAUDE_CONFIG_DIR; it copies ~/.claude/skills there before a run.
    HOME: ClassVar = {"global": "/logs/agent/sessions/CLAUDE.md", "skills": "~/.claude/skills"}


class OmnigraphCodexOptions(CodexOptions):
    arm: dict = arm_field()


class OmnigraphCodex(OmnigraphArm, Codex):
    options_model = OmnigraphCodexOptions
    HOME: ClassVar = {
        "global": (Codex._REMOTE_CODEX_HOME / "AGENTS.md").as_posix(),
        "skills": "~/.agents/skills",
    }
