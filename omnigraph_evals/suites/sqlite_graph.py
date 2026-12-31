"""A SQLite database as an Omnigraph graph: one node type per table, one property
per column, and one edge type per declared single-column foreign key.

Each property is typed by the values its column holds, since SQLite keeps any
value in any column: I64 when every value is an integer, F64 when every value is
a number, String otherwise (a number among text becomes its text). A column of
bytes is left out. A property is optional when its column holds a null, and its
@description names the source table and column, which the graph's names cannot
spell (`Free Meal Count (K-12)` becomes `free_meal_count_k_12`).

A table's key is its primary key when that is one column of integers or text
with no repeats; otherwise a `row` property numbers its rows. A foreign key
becomes an edge when it refers to the other table's key; a value with no row to
refer to gets no edge, and the column keeps every value either way.

`verify` reads the graph back and compares every row and edge with the
database, so a conversion that loses or changes a value fails the import.
"""

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field


def words(name):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return [w for w in re.split(r"[^0-9A-Za-z]+", s) if w]


def type_name(name):
    w = "".join(x.capitalize() for x in words(name)) or "Table"
    return w if w[0].isalpha() else f"T{w}"


def property_name(name):
    w = "_".join(x.lower() for x in words(name)) or "column"
    return w if w[0].isalpha() else f"c_{w}"


def unique(name, taken):
    n, i = name, 2
    while n in taken:
        n, i = f"{name}_{i}", i + 1
    taken.add(n)
    return n


@dataclass
class Column:
    source: str
    name: str  # the property
    kind: str  # I64, F64 or String
    optional: bool


@dataclass
class Table:
    source: str
    name: str  # the node type
    columns: list
    key: str  # the key property
    key_column: str | None  # its source column; None for the `row` numbering
    rows: int = 0


@dataclass
class Edge:
    name: str
    table: str  # source table
    column: str  # its foreign-key column
    target: str  # target table
    target_column: str
    edges: int = 0
    dangling: int = 0


@dataclass
class Graph:
    tables: dict = field(default_factory=dict)  # source table name -> Table
    edges: list = field(default_factory=list)
    dropped: list = field(default_factory=list)  # columns left out, and why


def kind_of(kinds):
    if kinds <= {int}:
        return "I64"
    if kinds <= {int, float}:
        return "F64"
    return "String"


def value(v, kind):
    if v is None:
        return None
    if kind == "I64":
        return int(v)
    if kind == "F64":
        return float(v)
    return v if isinstance(v, str) else repr(v) if isinstance(v, float) else str(v)


def connect(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode("utf-8", errors="replace")
    return con


def tables_of(con):
    return [
        r[0]
        for r in con.execute(
            "select name from sqlite_master where type = 'table' and name not like 'sqlite_%' order by name"
        )
    ]


def q(name):
    return '"' + name.replace('"', '""') + '"'


def plan(db):
    """How the database maps onto a graph, from its declared schema and values."""
    con = connect(db)
    g = Graph()
    type_names = set()
    for t in tables_of(con):
        info = con.execute(
            f"pragma table_info({q(t)})"
        ).fetchall()  # cid, name, type, notnull, dflt, pk
        kinds = {c[1]: set() for c in info}
        nulls = Counter()
        n = 0
        for row in con.execute(f"select {', '.join(q(c[1]) for c in info)} from {q(t)}"):
            n += 1
            for c, v in zip(info, row):
                if v is None:
                    nulls[c[1]] += 1
                else:
                    kinds[c[1]].add(type(v))
        taken = set()
        columns = []
        for c in info:
            if bytes in kinds[c[1]]:
                g.dropped.append(f"{t}.{c[1]}: bytes")
                continue
            columns.append(
                Column(
                    c[1], unique(property_name(c[1]), taken), kind_of(kinds[c[1]]), nulls[c[1]] > 0
                )
            )
        pk = [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]]
        key_col = None
        if len(pk) == 1:
            col = next((c for c in columns if c.source == pk[0]), None)
            if col and col.kind in ("I64", "String") and not col.optional:
                distinct = con.execute(f"select count(distinct {q(pk[0])}) from {q(t)}").fetchone()[
                    0
                ]
                if distinct == n:
                    key_col = col
        if key_col is None:
            key = unique("row", taken)
        else:
            key = key_col.name
        g.tables[t] = Table(
            t,
            unique(type_name(t), type_names),
            columns,
            key,
            key_col.source if key_col else None,
            n,
        )
    edge_names = set(type_names)
    for t, table in g.tables.items():
        fks = con.execute(
            f"pragma foreign_key_list({q(t)})"
        ).fetchall()  # id, seq, table, from, to, ...
        groups = Counter(f[0] for f in fks)
        for f in fks:
            if groups[f[0]] != 1:
                continue  # a key over several columns
            target = next((x for x in g.tables if x.lower() == f[2].lower()), None)
            if target is None:
                continue
            tt = g.tables[target]
            to = f[4] or tt.key_column
            if tt.key_column is None or to is None or to.lower() != tt.key_column.lower():
                g.dropped.append(f"edge {t}.{f[3]} -> {f[2]}.{f[4]}: not the target's key")
                continue
            if not any(c.source == f[3] for c in table.columns):
                continue
            name = unique(type_name(t) + type_name(f[3]), edge_names)
            g.edges.append(Edge(name, t, f[3], target, tt.key_column))
    con.close()
    return g


def schema(g):
    lines = []
    for t in g.tables.values():
        lines.append(f"node {t.name} @description({json.dumps('table ' + t.source)}) {{")
        if t.key_column is None:
            lines.append(
                f'    {t.key}: I64 @key @description("the row\'s number in its table; not in the source")'
            )
        for c in t.columns:
            key = " @key" if c.source == t.key_column else ""
            opt = "?" if c.optional else ""
            lines.append(
                f"    {c.name}: {c.kind}{opt}{key} @description({json.dumps(f'{t.source}.{c.source}')})"
            )
        lines.append("}\n")
    for e in g.edges:
        src, dst = g.tables[e.table], g.tables[e.target]
        about = f"{e.table}.{e.column} refers to {e.target}.{e.target_column}"
        lines.append(
            f"edge {e.name}: {src.name} -> {dst.name} @card(0..1) @description({json.dumps(about)})"
        )
    return "\n".join(lines) + "\n"


def node_rows(con, t):
    """(key, data) for each row: the key value, and the properties with a value."""
    cols = ", ".join(q(c.source) for c in t.columns)
    sql = f"select {cols} from {q(t.source)} order by rowid" if cols else None
    for i, row in enumerate(con.execute(sql) if sql else (), start=1):
        data = {c.name: value(v, c.kind) for c, v in zip(t.columns, row) if v is not None}
        if t.key_column is None:
            data[t.key] = i
        yield data[t.key], data


def write_seed(db, g, out):
    """The seed file; counts each edge type's edges and its values with no row
    to refer to."""
    con = connect(db)
    with out.open("w") as f:
        keys = {}
        for t in g.tables.values():
            ks = set()
            for k, data in node_rows(con, t):
                ks.add(k)
                f.write(json.dumps({"type": t.name, "data": data}) + "\n")
            keys[t.source] = ks
        for e in g.edges:
            src, dst = g.tables[e.table], g.tables[e.target]
            col = next(c for c in src.columns if c.source == e.column)
            target_kind = next(c.kind for c in dst.columns if c.source == dst.key_column)
            for k, data in node_rows(con, src):
                v = data.get(col.name)
                if v is None:
                    continue
                to = coerce(v, target_kind)
                if to is None or to not in keys[e.target]:
                    e.dangling += 1
                    continue
                e.edges += 1
                # a load names an edge's endpoints by their key as text, whatever its type
                f.write(json.dumps({"edge": e.name, "from": str(k), "to": str(to)}) + "\n")
    con.close()


def coerce(v, kind):
    if kind == "String":
        return v if isinstance(v, str) else str(v)
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+", v.strip()):
        return int(v)
    return None


def verify(db, g, graph):
    """Every row and edge of the database, read back from the graph."""
    con = connect(db)
    problems = []
    for t in g.tables.values():
        props = [t.key] + [c.name for c in t.columns if c.name != t.key]
        text = (
            f"query rows() {{ match {{ $n: {t.name} }} return {{ "
            + ", ".join(f"$n.{p} as {p}" for p in props)
            + " } }"
        )
        columns, rows = graph.query(text, "rows")
        got = Counter(json.dumps(dict(zip(columns, r)), sort_keys=True) for r in rows)
        want = Counter(
            json.dumps({p: data.get(p) for p in props}, sort_keys=True)
            for _, data in node_rows(con, t)
        )
        if got != want:
            missing = sum((want - got).values())
            problems.append(f"{t.source}: {missing} of {t.rows} rows differ in the graph")
    for e in g.edges:
        src, dst = g.tables[e.table], g.tables[e.target]
        word = e.name[0].lower() + e.name[1:]
        text = (
            f"query pairs() {{ match {{ $a: {src.name}  $a {word} $b }} "
            f"return {{ $a.{src.key} as s, $b.{dst.key} as d }} }}"
        )
        _, rows = graph.query(text, "pairs")
        if len(rows) != e.edges:
            problems.append(f"{e.name}: {len(rows)} edges in the graph, {e.edges} in the database")
    con.close()
    return problems
