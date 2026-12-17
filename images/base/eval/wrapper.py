#!/usr/bin/python3 -I
"""The arm's `omnigraph` (/usr/local/bin/omnigraph): its skill source and its
CLI output rules around the arm's binary. `prepare` writes the configuration
beside the binary (/opt/eval/lib/wrapper.json); the rules are explained at
CHANGES in omnigraph_eval.py. A call no rule applies to runs the binary as is;
for one a rule applies to, the streams its rules edit are held back, edited
and written when the binary exits, and the other streams pass straight through.
Standard library only."""

import json
import os
import re
import shutil
import subprocess
import sys

with open("/opt/eval/lib/wrapper.json") as f:
    conf = json.load(f)
binary, args = conf["binary"], sys.argv[1:]


def simulated(args):
    """(exit status, stdout, stderr) of a skill command the arm answers itself,
    or None: `skill` refused when the arm has no skill, and `skill show` and
    `skill export` served from an arm's own skill directory."""
    if args[:1] != ["skill"] or conf["skill"] == "builtin":
        return None
    if conf["skill"] == "none":
        return 2, "", "error: unrecognized subcommand 'skill'\n"
    if args[1:2] not in (["show"], ["export"]):
        return None
    skill, operands = conf["skill_dir"], [a for a in args[2:] if a[:1] != "-"]
    arg = operands[-1] if operands else ""
    if args[1] == "show":
        f = os.path.join(skill, arg or "SKILL.md")
        if os.path.isfile(f):
            with open(f) as fh:
                return 0, fh.read(), ""
        files = sorted(
            os.path.relpath(os.path.join(d, n), skill) for d, _, ns in os.walk(skill) for n in ns
        )
        return 1, "", f"Error: the skill has no {arg}; its files: {', '.join(files)}\n"
    if not arg:
        return 2, "", "error: export needs a directory\n"
    shutil.copytree(skill, arg, dirs_exist_ok=True)
    return 0, f"exported the omnigraph skill to {arg}\n", ""


def edit(text, rule):
    if "sub" in rule:
        return re.sub(rule["sub"], rule["with"], text, flags=re.MULTILINE)
    added = rule.get("prepend", rule.get("append"))
    if added.strip() in text:  # the CLI already prints it
        return text
    if not added.endswith("\n"):
        added += "\n"
    if "prepend" in rule:
        return added + text
    return text + ("\n" if text and not text.endswith("\n") else "") + added


def main():
    line = " ".join(args)
    rules = [r for r in conf["rules"] if re.search(r.get("when", {}).get("args", ""), line)]
    answer = simulated(args)
    if answer is not None:  # held whole, so the rules edit it as they would the binary's
        held = {"stdout", "stderr"}
        code, out = answer[0], {"stdout": answer[1], "stderr": answer[2]}
    elif not rules:
        os.execv(binary, [binary, *args])
    else:
        held = {r["stream"] for r in rules}
        p = subprocess.run(
            [binary, *args],
            stdout=subprocess.PIPE if "stdout" in held else None,
            stderr=subprocess.PIPE if "stderr" in held else None,
            check=False,
        )
        code = p.returncode
        out = {s: (getattr(p, s) or b"").decode(errors="surrogateescape") for s in held}
    for r in rules:
        want = r.get("when", {}).get("exit")
        if (want == "ok" and code) or (want == "fail" and not code):
            continue
        out[r["stream"]] = edit(out[r["stream"]], r)
    for s in ("stdout", "stderr"):
        if s in held:
            getattr(sys, s).buffer.write(out[s].encode(errors="surrogateescape"))
            getattr(sys, s).flush()
    return code


sys.exit(main())
