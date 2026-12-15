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


def serve_skill(skill, verb, operands):
    """`skill show` and `skill export` from an arm's own skill directory."""
    arg = operands[-1] if operands else ""
    if verb == "show":
        f = os.path.join(skill, arg or "SKILL.md")
        if os.path.isfile(f):
            with open(f) as fh:
                sys.stdout.write(fh.read())
            return 0
        files = sorted(
            os.path.relpath(os.path.join(d, n), skill) for d, _, ns in os.walk(skill) for n in ns
        )
        sys.stderr.write(f"Error: the skill has no {arg}; its files: {', '.join(files)}\n")
        return 1
    if not arg:
        sys.stderr.write("error: export needs a directory\n")
        return 2
    shutil.copytree(skill, arg, dirs_exist_ok=True)
    print(f"exported the omnigraph skill to {arg}")
    return 0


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
    if args[:1] == ["skill"] and conf["skill"] == "none":
        sys.stderr.write("error: unrecognized subcommand 'skill'\n")
        return 2
    if args[:1] == ["skill"] and conf["skill"] == "dir" and args[1:2] in (["show"], ["export"]):
        return serve_skill(conf["skill_dir"], args[1], [a for a in args[2:] if a[:1] != "-"])
    line = " ".join(args)
    rules = [r for r in conf["rules"] if re.search(r.get("when", {}).get("args", ""), line)]
    if not rules:
        os.execv(binary, [binary, *args])
    held = {r["stream"] for r in rules}
    p = subprocess.run(
        [binary, *args],
        stdout=subprocess.PIPE if "stdout" in held else None,
        stderr=subprocess.PIPE if "stderr" in held else None,
        check=False,
    )
    out = {s: (getattr(p, s) or b"").decode(errors="surrogateescape") for s in held}
    for r in rules:
        want = r.get("when", {}).get("exit")
        if (want == "ok" and p.returncode) or (want == "fail" and not p.returncode):
            continue
        out[r["stream"]] = edit(out[r["stream"]], r)
    for s in ("stdout", "stderr"):
        if s in held:
            getattr(sys, s).buffer.write(out[s].encode(errors="surrogateescape"))
            getattr(sys, s).flush()
    return p.returncode


sys.exit(main())
