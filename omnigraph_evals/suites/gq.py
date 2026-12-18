"""The named query blocks of a .gq file, each as its own text."""

import re

HEAD = re.compile(r"\bquery\s+(\w+)\s*\(")


def blocks(text):
    """{name: text} for each `query name(...) ... { ... }` at the top level.
    Braces inside strings and comments do not count."""
    out = {}
    i = 0
    while m := HEAD.search(text, i):
        start = m.start()
        if code_at(text, start) is False:
            i = m.end()
            continue
        end = block_end(text, m.end())
        out[m.group(1)] = text[start:end]
        i = end
    return out


def code_at(text, at):
    """False when `at` falls inside a string or comment."""
    return scan(text, 0, stop=at) is None


def block_end(text, i):
    """The index just past the `}` that closes the first top-level `{` from i."""
    end = scan(text, i)
    if end is None:
        raise ValueError("unclosed query block")
    return end


def scan(text, i, stop=None):
    """Walk from i, skipping strings and comments. With `stop`, return None if it
    is reached in code and the position if it is reached inside a string or a
    comment; without, return the index past the brace that closes the first
    `{` opened, or None."""
    depth, opened = 0, False
    n = len(text)
    while i < n:
        if stop is not None and i >= stop:
            return None
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if stop is not None and i < stop <= j:
                return stop
            i = j + 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            if stop is not None and i < stop <= j:
                return stop
            i = j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            if stop is not None and i < stop < j:
                return stop
            i = j
            continue
        if stop is None:
            if c == "{":
                depth, opened = depth + 1, True
            elif c == "}":
                depth -= 1
                if opened and depth == 0:
                    return i + 1
        i += 1
    return None


NODE = re.compile(r"\$(\w+)\s*:\s*([A-Z]\w*)")  # $p: Person
EDGE = re.compile(r"\$(\w+):\(?\s*([a-z]\w*)")  # $s:staffed, $e:(knows | likes)
ITEM = re.compile(
    r"^(?:(?P<agg>count|sum|avg|min|max)\(\s*(?P<distinct>distinct\s+)?)?"
    r"\$(?P<var>\w+)(?:\.(?P<prop>@?\w+))?\)?(?:\s+as\s+(?P<alias>\w+))?$"
)


SCHEMA_EDGE = re.compile(r"\bedge\s+(\w+)\s*:\s*(\w+)\s*->\s*(\w+)")
HOP = re.compile(
    r"\$(\w+)\s+(?:\$\w+:)?<?\(?\s*([a-z]\w*)(?:\s*\|[^)]*)?\)?>?(?:\{[\d,\s]+\})?\s+\$(\w+)"
)


def bound_types(block, schema=""):
    """{variable: the node or edge type it binds}: declared in the match
    (`$p: Person`, `$s:staffed`), or the endpoint of an edge it is reached by,
    read from the schema."""
    types = {v: t for v, t in NODE.findall(block)}
    for v, e in EDGE.findall(block):
        types.setdefault(v, e[0].upper() + e[1:])
    edges = {n[0].lower() + n[1:]: (a, b) for n, a, b in SCHEMA_EDGE.findall(schema)}
    hops = [(a, e, b) for a, e, b in HOP.findall(block) if e in edges]
    changed = True
    while changed:
        changed = False
        for a, e, b in hops:
            src, dst = edges[e]
            for v, t in ((a, src), (b, dst)):
                if v not in types:
                    types[v] = t
                    changed = True
    return types


def return_items(block):
    """The items of a query's return clause, as written."""
    m = re.search(r"\breturn\s+(?:distinct\s+)?\{", block)
    if not m:
        return []
    end = scan(block, m.end() - 1)
    body, parts, depth, cur = block[m.end() : end - 1], [], 0, ""
    for c in body:
        depth += c == "("
        depth -= c == ")"
        if c == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    parts.append(cur)
    items = []
    for part in parts:  # items may also stand one per line, with no comma
        lines = [x.strip() for x in part.splitlines() if x.strip()]
        if len(lines) > 1 and all(ITEM.match(x) for x in lines):
            items += lines
        elif lines:
            items.append(" ".join(lines))
    return items


def describe_columns(block, schema=""):
    """Each returned column, named and said in the graph's terms:
    `person` (Person.slug), `failures` (count of Evaluation), `late` (computed)."""
    types = bound_types(block, schema)
    out = []
    for item in return_items(block):
        item = " ".join(item.split())
        m = ITEM.match(item)
        if not m:
            alias = re.search(r"\bas\s+(\w+)$", item)
            out.append(f"`{alias[1] if alias else item}` (computed)")
            continue
        var, prop, agg = m["var"], m["prop"], m["agg"]
        t = types.get(var, f"${var}")
        name = m["alias"] or (f"{var}.{prop}" if prop else var)
        said = f"{t}.{prop}" if prop else t
        if agg:
            said = f"{agg} of {'distinct ' if m['distinct'] else ''}{said}"
        out.append(f"`{name}` ({said})")
    return out
