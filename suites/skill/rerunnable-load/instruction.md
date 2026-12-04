You are in a project directory that holds an Omnigraph graph at `./graph.omni`. Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH.

`links.jsonl` holds new project assignments. A nightly job will apply this file
more than once, so write `apply.sh`, a script that loads it into the graph in a
way that running it again never creates duplicates or loses existing data. You
may change `links.jsonl` if you need to. Run `apply.sh` twice.

Work only inside this directory. Do not ask questions: make reasonable choices and finish the task.
