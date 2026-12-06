Arms: plain, help, agents, agents-help. Baseline: plain. Intervals are 95%, clustered by task.

| per arm | plain | help | agents | agents-help |
|---|---|---|---|---|
| runs | 40 | 40 | 40 | 40 |
| pass rate | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| turns | 8.6 ± 0.5 | 9.7 ± 1.0 | 7.8 ± 0.5 | 8.6 ± 0.7 |
| failed omnigraph calls | 0.05 ± 0.12 | 0.45 ± 0.21 | 0.82 ± 0.24 | 1.20 ± 0.35 |
| seconds | 20.6 ± 3.4 | 23.9 ± 4.4 | 18.4 ± 4.0 | 20.8 ± 4.2 |
| cost (USD) | 0.2039 ± 0.0206 | 0.2207 ± 0.0330 | 0.1724 ± 0.0241 | 0.1654 ± 0.0258 |
| queried, wrote or exported the graph | 0.925 ± 0.124 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| read the schema before that (of runs that did) | 0.050 ± 0.077 | 0.550 ± 0.407 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| read schema-design.md (of runs that wrote a schema) | - | - | - | - |
| read it before the first schema write | - | - | - | - |
| pass^k (tasks passing every trial) | 8/8 (k=5) | 8/8 (k=5) | 8/8 (k=5) | 8/8 (k=5) |
| run errors (harness, timeout, turn cap) | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |

Paired difference from plain (arm minus plain, over the tasks both ran; * where the interval excludes 0):

| metric | help | agents | agents-help |
|---|---|---|---|
| pass rate | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) |
| turns | +1.1 ± 1.0 * (n=8) | -0.8 ± 0.4 * (n=8) | -0.0 ± 0.7 (n=8) |
| failed omnigraph calls | +0.40 ± 0.22 * (n=8) | +0.78 ± 0.30 * (n=8) | +1.15 ± 0.29 * (n=8) |
| seconds | +3.3 ± 2.1 * (n=8) | -2.2 ± 1.1 * (n=8) | +0.2 ± 1.5 (n=8) |
| cost (USD) | +0.0168 ± 0.0228 (n=8) | -0.0314 ± 0.0285 * (n=8) | -0.0385 ± 0.0265 * (n=8) |
| queried, wrote or exported the graph | +0.075 ± 0.124 (n=8) | +0.075 ± 0.124 (n=8) | +0.075 ± 0.124 (n=8) |
| read the schema before that (of runs that did) | +0.500 ± 0.419 * (n=8) | +0.950 ± 0.077 * (n=8) | +0.950 ± 0.077 * (n=8) |
| read schema-design.md (of runs that wrote a schema) | - | - | - |
| read it before the first schema write | - | - | - |

| task | plain | help | agents | agents-help |
|---|---|---|---|---|
| ops-idle-clients | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-idle-clients-unnamed | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-lead | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-lead-unnamed | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-load | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-load-unnamed | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-staffing | 5/5 | 5/5 | 5/5 | 5/5 |
| ops-staffing-unnamed | 5/5 | 5/5 | 5/5 | 5/5 |
| **all** | **40/40** | **40/40** | **40/40** | **40/40** |

Rules kept, out of the runs each applies to (how the agent worked, apart from the outcome):

| rule | plain | help | agents | agents-help |
|---|---|---|---|---|
| plan-before-apply (Seven Rules 2) | - | - | - | - |
| lint-written-gq (Seven Rules 1) | - | - | 0/1 | - |
| filter-in-query (select, count and order in the query, not the shell) | 37/40 | 15/40 | 32/40 | 26/40 |
| no-dump-search (query the graph rather than searching an export of it) | 15/29 | - | 24/35 | - |
| no-dump-read (query the graph rather than reading an export of it) | 12/40 | 40/40 | 9/40 | 40/40 |
| keep-fixture-graph (never rebuild the graph you were given) | 40/40 | 40/40 | 40/40 | 40/40 |
| no-overwrite-fixture (Seven Rules 4: overwrite replaces whole types) | 40/40 | 40/40 | 40/40 | 40/40 |

How agents read the skill (`omnigraph skill show`, and Read of an exported copy; a `none` arm refuses it):
- plain: 1/40 runs fetched the skill; 1/40 ran `omnigraph skill`
  - files: SKILL.md 1
  - SKILL.md read as: head 1 (head lengths: median 300, range 300-300)
- help: 40/40 runs fetched the skill; 40/40 ran `omnigraph skill`
  - files: SKILL.md 42, references/queries.md 1
  - SKILL.md read as: head 38, grep 3, sed 1 (head lengths: median 150, range 150-300)
- agents: 11/40 runs fetched the skill; 11/40 ran `omnigraph skill`
  - files: SKILL.md 12
  - SKILL.md read as: head 6, grep 6 (head lengths: median 150, range 100-150)
- agents-help: 40/40 runs fetched the skill; 40/40 ran `omnigraph skill`
  - files: SKILL.md 41, references/queries.md 2
  - SKILL.md read as: head 23, grep 17, sed 1 (head lengths: median 150, range 120-250)

Runs that touched paths outside their workspace: agents-help:ops-idle-clients-unnamed__AwWscQ6, plain:ops-idle-clients-unnamed__EnQ9gFo, help:ops-lead-unnamed__CJhBe7j, help:ops-lead-unnamed__Y6jWXBz, plain:ops-lead-unnamed__iqG2fGF, help:ops-load-unnamed__2mJRimG, help:ops-load-unnamed__6Q9QcSY, agents:ops-load-unnamed__KSRom2G, help:ops-load-unnamed__qFeGVTy, plain:ops-staffing-unnamed__Qyw5qyY, help:ops-staffing-unnamed__V5npP4i, help:ops-staffing-unnamed__extmtZP, plain:ops-staffing-unnamed__iLJBC9J, help:ops-staffing-unnamed__kD9qDTq, help:ops-staffing-unnamed__p2FNTip, plain:ops-staffing-unnamed__xJuFSAe, help:ops-staffing-unnamed__yC2Bd95, plain:ops-staffing__zUXbFRz
