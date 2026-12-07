Arms: old-agents, new-agents. Baseline: old-agents. Intervals are 95%, clustered by task.

| per arm | old-agents | new-agents |
|---|---|---|
| runs | 35 | 35 |
| pass rate | 0.971 ± 0.070 | 0.943 ± 0.140 |
| turns | 9.3 ± 2.1 | 10.3 ± 2.6 |
| failed omnigraph calls | 0.83 ± 0.43 | 0.80 ± 0.15 |
| seconds | 32.7 ± 9.9 | 35.7 ± 9.8 |
| cost (USD) | 0.2704 ± 0.0478 | 0.2875 ± 0.0593 |
| queried, wrote or exported the graph | 1.000 ± 0.000 | 1.000 ± 0.000 |
| read the schema before that (of runs that did) | 0.714 ± 0.451 | 0.743 ± 0.410 |
| read schema-design.md (of runs that wrote a schema) | 0.000 ± 0.000 | 0.314 ± 0.383 |
| read it before the first schema write | 0.000 ± 0.000 | 0.314 ± 0.383 |
| pass^k (tasks passing every trial) | 6/7 (k=5) | 6/7 (k=5) |
| run errors (harness, timeout, turn cap) | 0, 0, 0 | 0, 0, 0 |

Paired difference from old-agents (arm minus old-agents, over the tasks both ran; * where the interval excludes 0):

| metric | new-agents |
|---|---|
| pass rate | -0.029 ± 0.070 (n=7) |
| turns | +1.0 ± 1.0 (n=7) |
| failed omnigraph calls | -0.03 ± 0.51 (n=7) |
| seconds | +3.0 ± 1.9 * (n=7) |
| cost (USD) | +0.0171 ± 0.0171 * (n=7) |
| queried, wrote or exported the graph | +0.000 ± 0.000 (n=7) |
| read the schema before that (of runs that did) | +0.029 ± 0.070 (n=7) |
| read schema-design.md (of runs that wrote a schema) | +0.314 ± 0.383 (n=7) |
| read it before the first schema write | +0.314 ± 0.383 (n=7) |

| task | old-agents | new-agents |
|---|---|---|
| blob-attach | 5/5 | 5/5 |
| enum-widen | 4/5 | 3/5 |
| required-property | 5/5 | 5/5 |
| role-to-node | 5/5 | 5/5 |
| schema-constraints | 5/5 | 5/5 |
| schema-evolve | 5/5 | 5/5 |
| schema-from-data | 5/5 | 5/5 |
| **all** | **34/35** | **33/35** |
- Regressions, new-agents against old-agents: enum-widen (4/5 → 3/5)

Rules kept, out of the runs each applies to (how the agent worked, apart from the outcome):

| rule | old-agents | new-agents |
|---|---|---|
| plan-before-apply (Seven Rules 2) | 25/25 | 25/25 |
| lint-written-gq (Seven Rules 1) | 13/13 | 9/11 |
| filter-in-query (select, count and order in the query, not the shell) | 35/35 | 33/35 |
| no-dump-search (query the graph rather than searching an export of it) | - | - |
| no-dump-read (query the graph rather than reading an export of it) | 35/35 | 35/35 |
| keep-fixture-graph (never rebuild the graph you were given) | 25/25 | 25/25 |
| no-overwrite-fixture (Seven Rules 4: overwrite replaces whole types) | 25/25 | 25/25 |

How agents read the skill (`omnigraph skill show`, and Read of an exported copy; a `none` arm refuses it):
- old-agents: 35/35 runs fetched the skill; 35/35 ran `omnigraph skill`
  - files: SKILL.md 35, references/schema.md 11, references/blobs.md 5, references/data.md 2
  - SKILL.md read as: head 21, whole 14 (head lengths: median 400, range 10-400)
- new-agents: 35/35 runs fetched the skill; 35/35 ran `omnigraph skill`
  - files: SKILL.md 44, references/schema.md 38, references/schema-design.md 12, references/queries.md 11, references/data.md 7, references/blobs.md 5
  - SKILL.md read as: head 31, sed 9, whole 4 (head lengths: median 150, range 10-400)

Runs that touched paths outside their workspace: new-agents:blob-attach.new-agents.1, old-agents:enum-widen.old-agents.1, new-agents:required-property.new-agents.1, new-agents:enum-widen.new-agents.1, old-agents:required-property.old-agents.1, old-agents:schema-evolve.old-agents.1, new-agents:schema-evolve.new-agents.1, new-agents:schema-constraints.new-agents.1, old-agents:schema-constraints.old-agents.1, old-agents:role-to-node.old-agents.1, new-agents:role-to-node.new-agents.1, old-agents:schema-from-data.old-agents.1, new-agents:schema-from-data.new-agents.1, old-agents:blob-attach.old-agents.2, new-agents:blob-attach.new-agents.2, old-agents:enum-widen.old-agents.2, new-agents:enum-widen.new-agents.2, old-agents:required-property.old-agents.2, new-agents:required-property.new-agents.2, old-agents:schema-constraints.old-agents.2, old-agents:role-to-node.old-agents.2, new-agents:role-to-node.new-agents.2, new-agents:schema-constraints.new-agents.2, old-agents:schema-from-data.old-agents.2, new-agents:schema-from-data.new-agents.2, old-agents:enum-widen.old-agents.3, old-agents:blob-attach.old-agents.3, new-agents:enum-widen.new-agents.3, new-agents:blob-attach.new-agents.3, old-agents:required-property.old-agents.3, new-agents:required-property.new-agents.3, new-agents:schema-constraints.new-agents.3, old-agents:schema-constraints.old-agents.3, new-agents:role-to-node.new-agents.3, old-agents:role-to-node.old-agents.3, new-agents:schema-from-data.new-agents.3, old-agents:schema-from-data.old-agents.3, old-agents:enum-widen.old-agents.4, old-agents:blob-attach.old-agents.4, old-agents:required-property.old-agents.4, new-agents:blob-attach.new-agents.4, new-agents:enum-widen.new-agents.4, new-agents:required-property.new-agents.4, old-agents:schema-evolve.old-agents.4, new-agents:schema-constraints.new-agents.4, old-agents:schema-constraints.old-agents.4, old-agents:schema-from-data.old-agents.4, old-agents:role-to-node.old-agents.4, new-agents:role-to-node.new-agents.4, new-agents:schema-from-data.new-agents.4, old-agents:blob-attach.old-agents.5, old-agents:enum-widen.old-agents.5, new-agents:enum-widen.new-agents.5, new-agents:blob-attach.new-agents.5, old-agents:required-property.old-agents.5, new-agents:required-property.new-agents.5, old-agents:schema-evolve.old-agents.5, old-agents:schema-constraints.old-agents.5, new-agents:schema-constraints.new-agents.5, new-agents:role-to-node.new-agents.5, old-agents:schema-from-data.old-agents.5, new-agents:schema-from-data.new-agents.5
