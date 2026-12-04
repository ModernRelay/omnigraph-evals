You are in a project directory that holds an Omnigraph graph at `./graph.omni`. Omnigraph is a graph database; its `omnigraph` command-line tool is on PATH.

Roles are about to get data of their own. Replace the `role` property of Person
with a `Role` node type, keyed by `slug` (the role's name, such as `engineer`),
and a `HasRole` edge from each person to their role. Every person keeps their
role, and Person no longer has a `role` property.

Work only inside this directory. Do not ask questions: make reasonable choices and finish the task.
