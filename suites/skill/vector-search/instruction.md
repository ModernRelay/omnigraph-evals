You are in a project directory that holds an Omnigraph graph at `./graph.omni`. Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH.

`vectors.jsonl` holds a 4-number embedding for each project. Store them in the
graph. Then write a read query named `similar_projects` in `queries.gq` that
takes a team slug `team` and a vector `v`, and returns the slugs of the two
projects owned by that team whose embeddings are nearest to `v`, nearest first.

Work only inside this directory. Do not ask questions: make reasonable choices and finish the task.
