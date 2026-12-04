Arms: old-agents, new-agents, old-global, new-global. Baseline: old-agents. Intervals are 95%, clustered by task.

| per arm | old-agents | new-agents | old-global | new-global |
|---|---|---|---|---|
| runs | 40 | 40 | 40 | 40 |
| pass rate | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| turns | 8.6 ± 0.5 | 6.4 ± 0.8 | 8.8 ± 0.8 | 6.6 ± 0.6 |
| failed omnigraph calls | 1.40 ± 0.20 | 0.20 ± 0.25 | 0.65 ± 0.21 | 0.15 ± 0.12 |
| seconds | 37.2 ± 10.1 | 27.1 ± 6.4 | 41.1 ± 17.3 | 26.2 ± 8.8 |
| cost (USD) | 0.2165 ± 0.0273 | 0.1681 ± 0.0113 | 0.2132 ± 0.0281 | 0.1684 ± 0.0078 |
| queried, wrote or exported the graph | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| read the schema before that (of runs that did) | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.000 ± 0.000 |
| read schema-design.md (of runs that wrote a schema) | - | - | - | - |
| read it before the first schema write | - | - | - | - |
| pass^k (tasks passing every trial) | 8/8 (k=5) | 8/8 (k=5) | 8/8 (k=5) | 8/8 (k=5) |
| run errors (harness, timeout, turn cap) | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |

Paired difference from old-agents (arm minus old-agents, over the tasks both ran; * where the interval excludes 0):

| metric | new-agents | old-global | new-global |
|---|---|---|---|
| pass rate | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) |
| turns | -2.2 ± 0.4 * (n=8) | +0.2 ± 0.5 (n=8) | -2.0 ± 0.7 * (n=8) |
| failed omnigraph calls | -1.20 ± 0.32 * (n=8) | -0.75 ± 0.26 * (n=8) | -1.25 ± 0.21 * (n=8) |
| seconds | -10.1 ± 6.1 * (n=8) | +3.9 ± 17.5 (n=8) | -11.1 ± 15.4 (n=8) |
| cost (USD) | -0.0483 ± 0.0215 * (n=8) | -0.0032 ± 0.0254 (n=8) | -0.0480 ± 0.0232 * (n=8) |
| queried, wrote or exported the graph | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) |
| read the schema before that (of runs that did) | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) | +0.000 ± 0.000 (n=8) |
| read schema-design.md (of runs that wrote a schema) | - | - | - |
| read it before the first schema write | - | - | - |

| task | old-agents | new-agents | old-global | new-global |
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

| rule | old-agents | new-agents | old-global | new-global |
|---|---|---|---|---|
| plan-before-apply (Seven Rules 2) | - | - | - | - |
| lint-written-gq (Seven Rules 1) | - | 0/2 | 0/1 | 0/2 |
| filter-in-query (select, count and order in the query, not the shell) | 22/40 | 36/40 | 24/40 | 38/40 |
| no-dump-search (query the graph rather than searching an export of it) | 22/30 | - | 22/30 | - |
| no-dump-read (query the graph rather than reading an export of it) | 10/40 | 40/40 | 8/40 | 40/40 |
| keep-fixture-graph (never rebuild the graph you were given) | 40/40 | 40/40 | 40/40 | 40/40 |
| no-overwrite-fixture (Seven Rules 4: overwrite replaces whole types) | 40/40 | 40/40 | 40/40 | 40/40 |

How agents read the skill (`omnigraph skill show`, and Read of an exported copy; a `none` arm refuses it):
- old-agents: 10/40 runs fetched the skill; 10/40 ran `omnigraph skill`
  - files: SKILL.md 10, ) 1
  - SKILL.md read as: grep 8, head 2 (head lengths: median 150, range 150-150)
- new-agents: 40/40 runs fetched the skill; 40/40 ran `omnigraph skill`
  - files: SKILL.md 40, references/queries.md 2
  - SKILL.md read as: head 40 (head lengths: median 150, range 100-150)
- old-global: 9/40 runs fetched the skill; 9/40 ran `omnigraph skill`
  - files: SKILL.md 9
  - SKILL.md read as: head 6, grep 3 (head lengths: median 150, range 150-150)
- new-global: 40/40 runs fetched the skill; 40/40 ran `omnigraph skill`
  - files: SKILL.md 41, references/queries.md 3
  - SKILL.md read as: head 38, whole 2, sed 1 (head lengths: median 150, range 100-300)

Runs that touched paths outside their workspace: new-agents:ops-idle-clients-unnamed.new-agents.1, old-agents:ops-idle-clients.old-agents.1, old-global:ops-idle-clients-unnamed.old-global.1, old-agents:ops-idle-clients-unnamed.old-agents.1, new-global:ops-idle-clients.new-global.1, old-agents:ops-lead-unnamed.old-agents.1, old-agents:ops-lead.old-agents.1, old-global:ops-lead.old-global.1, old-agents:ops-load-unnamed.old-agents.1, old-agents:ops-load.old-agents.1, old-agents:ops-staffing-unnamed.old-agents.1, old-global:ops-staffing-unnamed.old-global.1, old-global:ops-load.old-global.1, old-global:ops-load-unnamed.old-global.1, old-agents:ops-staffing.old-agents.1, old-global:ops-staffing.old-global.1, new-global:ops-staffing.new-global.1, old-global:ops-idle-clients-unnamed.old-global.2, new-agents:ops-idle-clients-unnamed.new-agents.2, old-agents:ops-idle-clients-unnamed.old-agents.2, old-global:ops-idle-clients.old-global.2, old-global:ops-lead-unnamed.old-global.2, old-agents:ops-lead.old-agents.2, old-global:ops-lead.old-global.2, new-agents:ops-load-unnamed.new-agents.2, old-global:ops-staffing-unnamed.old-global.2, old-global:ops-load.old-global.2, old-global:ops-staffing.old-global.2, old-agents:ops-staffing.old-agents.2, old-agents:ops-idle-clients.old-agents.3, old-global:ops-idle-clients-unnamed.old-global.3, old-global:ops-idle-clients.old-global.3, old-global:ops-lead-unnamed.old-global.3, old-global:ops-lead.old-global.3, old-global:ops-load-unnamed.old-global.3, new-agents:ops-load.new-agents.3, old-agents:ops-load-unnamed.old-agents.3, old-agents:ops-load.old-agents.3, old-global:ops-load.old-global.3, new-global:ops-staffing-unnamed.new-global.3, old-agents:ops-staffing.old-agents.3, old-global:ops-staffing.old-global.3, old-agents:ops-idle-clients-unnamed.old-agents.4, old-global:ops-idle-clients-unnamed.old-global.4, old-agents:ops-idle-clients.old-agents.4, old-global:ops-idle-clients.old-global.4, old-agents:ops-lead-unnamed.old-agents.4, old-global:ops-lead-unnamed.old-global.4, old-agents:ops-lead.old-agents.4, old-global:ops-lead.old-global.4, old-agents:ops-load.old-agents.4, old-agents:ops-staffing-unnamed.old-agents.4, old-global:ops-staffing-unnamed.old-global.4, old-global:ops-load.old-global.4, new-global:ops-staffing-unnamed.new-global.4, old-agents:ops-staffing.old-agents.4, old-global:ops-staffing.old-global.4, old-global:ops-idle-clients-unnamed.old-global.5, old-agents:ops-idle-clients-unnamed.old-agents.5, old-agents:ops-idle-clients.old-agents.5, old-global:ops-lead-unnamed.old-global.5, new-global:ops-idle-clients.new-global.5, old-global:ops-idle-clients.old-global.5, old-agents:ops-lead.old-agents.5, old-global:ops-lead.old-global.5, old-agents:ops-load-unnamed.old-agents.5, old-agents:ops-load.old-agents.5, old-agents:ops-staffing-unnamed.old-agents.5, old-global:ops-load.old-global.5, new-global:ops-staffing-unnamed.new-global.5, old-global:ops-staffing.old-global.5, new-global:ops-staffing.new-global.5
