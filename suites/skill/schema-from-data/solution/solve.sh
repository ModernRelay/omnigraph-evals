#!/bin/sh
set -e
eval-prepare
cd /app
cat > schema.pg <<'PG'
node Author {
    slug: String @key
    name: String
    born: Date
}

node Book {
    slug: String @key
    title: String
    year: I32
    genre: enum(science-fiction, fantasy)
    tags: [String]
    rating: F64?
}

edge Wrote: Author -> Book {
    primary: Bool
}

edge Influenced: Author -> Author
PG
omnigraph init --schema schema.pg ./library.omni
omnigraph load --data library.jsonl --mode overwrite --target ./library.omni
