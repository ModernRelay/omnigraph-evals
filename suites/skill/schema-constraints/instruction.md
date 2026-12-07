You are in a project directory. Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH.

`tracker.jsonl` holds an issue tracker's data in Omnigraph's load format. Write
`schema.pg` for it, create a new graph at `./tracker.omni` with that schema,
and load the data. Every node is identified by its `slug`. The schema must
enforce these rules, so that the graph refuses data that breaks them:

- no two issues share a `number`;
- an issue is assigned to at most one user;
- every comment is on exactly one issue.

Work only inside this directory. Do not ask questions: make reasonable choices and finish the task.
