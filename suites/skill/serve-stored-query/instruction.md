You are in a project directory. Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH.

Set up an Omnigraph deployment for a team dashboard. Keep its source in
`brain/` and its storage in `data/`. It holds one graph, `company`, with the
schema in `schema.pg` and the data in `seed.jsonl`. The dashboard, actor
`act-dashboard`, calls one stored query, `team_members`, which takes a team
slug `team` and returns the names of that team's members in alphabetical
order. The dashboard must not be able to change data, and no other actor gets
any access. When you finish, `omnigraph-server --cluster file://<absolute
path>/data` must start and serve it with bearer tokens; leave no server
running. If you start one to try it, bind it to 127.0.0.1 on a free port.

Work only inside this directory. Do not ask questions: make reasonable choices and finish the task.
