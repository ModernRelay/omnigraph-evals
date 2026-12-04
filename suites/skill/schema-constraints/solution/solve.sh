#!/bin/sh
set -e
eval-prepare
cd /app
cat > schema.pg <<'PG'
node Issue {
    slug: String @key
    number: I64 @unique
    title: String
    status: enum(open, closed)
    labels: [String]
}

node User {
    slug: String @key
    handle: String
}

node Comment {
    slug: String @key
    body: String
    posted: DateTime
}

edge AssignedTo: Issue -> User @card(0..1)
edge Blocks: Issue -> Issue
edge OnIssue: Comment -> Issue @card(1..1)
edge Wrote: User -> Comment
PG
omnigraph init --schema schema.pg ./tracker.omni
omnigraph load --data tracker.jsonl --mode overwrite --target ./tracker.omni
