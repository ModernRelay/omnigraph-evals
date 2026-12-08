"""Claude Code, set up as one arm of an Omnigraph eval.

An arm says which Omnigraph CLI the agent runs and what it knows about it.
It is the `arm` keyword of an agent entry in a job file:

    agents:
      - name: help
        import_path: omnigraph_evals.agent:OmnigraphClaudeCode
        model_name: anthropic/claude-opus-5-5
        kwargs:
          arm: {omnigraph: v0.18.0, skill: builtin, hint: true, help: true}

- `omnigraph`: an installed release (`v0.18.0`), or a host directory holding
  `omnigraph` and `omnigraph-server` Linux builds, uploaded into the trial.
- `skill`: `none` (refused, the binary's copy blanked), `builtin`, or a host
  directory holding a skill (`SKILL.md` and `references/`).
- `hint`, `help`, `exportnote`, `schemaguide`: simulated CLI changes.
- `agents`, `global`: onboarding's project and global agent files, cut from the
  arm's own onboarding guide; `installed`: the skill installed for Claude Code.

The container's `eval-prepare` does the work (images/base/eval), in
`configure()`, which Harbor runs on every trial; `install()` is skipped with
`skip_install`. Harbor groups its statistics by the agent's name, so the name
says the arm: `claude-code[v0.18.0,builtin,help,hint]`.
"""

import json
import shlex
from pathlib import Path

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions
from pydantic import Field


class OmnigraphOptions(ClaudeCodeOptions):
    arm: dict = Field(default_factory=dict, description="The arm: see this module's docstring.")


class OmnigraphClaudeCode(ClaudeCode):
    options_model = OmnigraphOptions

    def arm_label(self) -> str:
        """The arm in a few words: CLI, skill, then the options it turns on."""
        arm = self.options.arm
        words = [
            Path(str(arm.get("omnigraph") or "default")).name,
            Path(str(arm.get("skill") or "builtin")).name,
        ]
        words += sorted(k for k, v in arm.items() if k not in ("omnigraph", "skill") and v)
        return f"{self.name()}[{','.join(words)}]"

    def to_agent_info(self):
        return super().to_agent_info().model_copy(update={"name": self.arm_label()})

    async def configure(self, environment) -> None:
        await super().configure(environment)
        arm = dict(self.options.arm)
        skill = arm.get("skill", "builtin")
        if skill not in ("none", "builtin"):
            if not (Path(skill) / "SKILL.md").is_file():
                raise ValueError(f"arm skill {skill} has no SKILL.md")
            await environment.upload_dir(Path(skill), "/opt/eval/arm-skill")
            arm["skill"] = "dir"
        version = arm.get("omnigraph", "")
        if version and not version.startswith("v"):
            if not (Path(version) / "omnigraph").is_file():
                raise ValueError(f"arm omnigraph {version} has no omnigraph binary")
            await environment.upload_dir(Path(version), "/opt/omnigraph/local")
            arm["omnigraph"] = "/opt/omnigraph/local"
        await self.exec_as_root(
            environment, command=f"EVAL_ARM={shlex.quote(json.dumps(arm))} eval-prepare"
        )
