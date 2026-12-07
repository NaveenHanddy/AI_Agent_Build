"""Code checks on a database design: the FR-006 consistency review (docs/DESIGN_AGENTS.md).
Problems go back to the model once, and edits are refused with them. Everything the SQL
generator (designs.sql) writes passes through here first, so the script contains only checked
names, types, defaults and check expressions."""
import re

from designs.checks import check_codes, check_mermaid, duplicates, norm

IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
# PostgreSQL reserved key words (and a few that are reserved in some positions).
RESERVED = set("""
all analyse analyze and any array as asc asymmetric authorization binary both case cast check collate collation
column concurrently constraint create cross current_catalog current_date current_role current_schema current_time
current_timestamp current_user default deferrable desc distinct do else end except false fetch for foreign freeze
from full grant group having ilike in initially inner intersect into is isnull join lateral leading left like
limit localtime localtimestamp natural not notnull null offset on only or order outer overlaps placing primary
references returning right select session_user similar some symmetric table tablesample then to trailing true
union unique user using variadic verbose when where window with
""".split())

SIMPLE_TYPES = {"bigint", "integer", "smallint", "boolean", "text", "date", "timestamptz", "uuid", "jsonb", "bytea"}
_VARCHAR = re.compile(r"^varchar\((\d{1,8})\)$")
_NUMERIC = re.compile(r"^numeric\((\d{1,4}),\s*(\d{1,4})\)$")
_DEFAULT = re.compile(
    r"^(?:-?\d+(?:\.\d+)?|'(?:[^'\\]|'')*'|true|false|null|now\(\)|current_date|current_timestamp|gen_random_uuid\(\))$",
    re.IGNORECASE,
)
_TOKEN = re.compile(r"\s*(?:(?P<num>-?\d+(?:\.\d+)?)|(?P<str>'(?:[^'\\]|'')*')|(?P<op><>|!=|<=|>=|=|<|>)|(?P<word>[A-Za-z_][A-Za-z0-9_]*)|(?P<punct>[(),]))")
_EXPR_WORDS = {"and", "or", "not", "in", "is", "null", "true", "false"}


def normal_type(value: str) -> str:
    return re.sub(r"\s+", "", value.strip().lower()).replace(",", ", ")


def type_error(value: str) -> str | None:
    t = normal_type(value)
    if t in SIMPLE_TYPES:
        return None
    if m := _VARCHAR.match(t):
        return None if 1 <= int(m.group(1)) <= 10485760 else "varchar length must be 1 to 10485760"
    if m := _NUMERIC.match(t):
        p, s = int(m.group(1)), int(m.group(2))
        return None if 1 <= p <= 1000 and 0 <= s <= p else "numeric needs 1 <= precision <= 1000 and 0 <= scale <= precision"
    return "not an allowed type (bigint, integer, smallint, boolean, text, varchar(n), numeric(p,s), date, timestamptz, uuid, jsonb, bytea)"


def name_error(name: str) -> str | None:
    if not IDENTIFIER.match(name):
        return "is not a lower_snake_case identifier (a-z, 0-9, _; at most 63 characters)"
    if name in RESERVED:
        return "is a reserved word"
    return None


def expression_error(expression: str, columns: set[str]) -> str | None:
    """Only the table's own columns, literals, comparisons, AND, OR, NOT, IN and IS NULL."""
    pos, depth, tokens = 0, 0, []
    text = expression.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            return f"has a character that is not allowed near '{text[pos:pos + 10]}'"
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "word":
            word = value.lower()
            if word not in _EXPR_WORDS and text[pos:].lstrip().startswith("("):
                return "calls a function, which is not allowed"
            if word not in _EXPR_WORDS and value not in columns:
                return f"uses '{value}', which is not a column of this table"
            kind = "keyword" if word in _EXPR_WORDS else "column"
        if value == "(":
            depth += 1
            if tokens and tokens[-1][0] == "column":
                return "calls a function, which is not allowed"
        elif value == ")":
            depth -= 1
            if depth < 0:
                return "has unbalanced parentheses"
        tokens.append((kind, value))
    if depth != 0:
        return "has unbalanced parentheses"
    if not tokens:
        return "is empty"
    return None


def database_checks(content: dict, active: set[str], to_cover: set[str], architecture: dict | None = None) -> list[str]:
    """`architecture` is the approved architecture's content (not used by any check yet), so the
    checks need no saved rows (the evaluation runner calls them too)."""
    errors: list[str] = []
    tables = content.get("tables", [])
    entities = content.get("entities", [])

    for name in duplicates([e["name"] for e in entities]):
        errors.append(f"Duplicate entity name: {name}.")
    for name in duplicates([t["name"] for t in tables]):
        errors.append(f"Duplicate table name: {name}.")

    by_name = {t["name"]: t for t in tables}
    columns_of = {t["name"]: {c["name"]: c for c in t["columns"]} for t in tables}
    entity_names = {norm(e["name"]) for e in entities}
    constraint_names: list[str] = []

    for table in tables:
        tname = table["name"]
        where = f"Table {tname}"
        if problem := name_error(tname):
            errors.append(f"{where}: the name {problem}.")
        cols = columns_of[tname]
        for name in duplicates([c["name"] for c in table["columns"]]):
            errors.append(f"{where}: duplicate column {name}.")
        for column in table["columns"]:
            if problem := name_error(column["name"]):
                errors.append(f"{where}: column {column['name']} {problem}.")
            if problem := type_error(column["type"]):
                errors.append(f"{where}: column {column['name']} type '{column['type']}' is {problem}.")
            if column["default"] and not _DEFAULT.match(column["default"].strip()):
                errors.append(f"{where}: column {column['name']} default must be a literal, now(), current_date, current_timestamp or gen_random_uuid().")
        if norm(table["entity"]) not in entity_names:
            errors.append(f"{where}: entity '{table['entity']}' does not exist.")

        if not table["primary_key"]:
            errors.append(f"{where}: has no primary key.")
        for name in table["primary_key"]:
            if name not in cols:
                errors.append(f"{where}: primary key column {name} does not exist.")

        for fk in table["foreign_keys"]:
            label = f"{where}: foreign key ({', '.join(fk['columns'])})"
            missing = [c for c in fk["columns"] if c not in cols]
            if missing:
                errors.append(f"{label}: column {', '.join(missing)} does not exist.")
            target = by_name.get(fk["references_table"])
            if target is None:
                errors.append(f"{label}: table {fk['references_table']} does not exist.")
                continue
            target_cols = columns_of[target["name"]]
            missing = [c for c in fk["references_columns"] if c not in target_cols]
            if missing:
                errors.append(f"{label}: {target['name']} has no column {', '.join(missing)}.")
                continue
            if len(fk["columns"]) != len(fk["references_columns"]):
                errors.append(f"{label}: {len(fk['columns'])} column(s) reference {len(fk['references_columns'])}.")
                continue
            if any(c not in cols for c in fk["columns"]):
                continue
            for mine, theirs in zip(fk["columns"], fk["references_columns"]):
                if normal_type(cols[mine]["type"]) != normal_type(target_cols[theirs]["type"]):
                    errors.append(f"{label}: {mine} is {cols[mine]['type']} but {target['name']}.{theirs} is {target_cols[theirs]['type']}.")
                if fk["on_delete"] == "set_null" and not cols[mine]["nullable"]:
                    errors.append(f"{label}: on_delete set_null needs {mine} to be nullable.")
            keys = [list(target["primary_key"])] + [i["columns"] for i in target["indexes"] if i["unique"]]
            keys += [[c["name"]] for c in target["columns"] if c["unique"]]
            if sorted(fk["references_columns"]) not in [sorted(k) for k in keys]:
                errors.append(f"{label}: {target['name']}({', '.join(fk['references_columns'])}) must be its primary key or unique.")

        for repeated in duplicates([",".join(i["columns"]) for i in table["indexes"]]):
            errors.append(f"{where}: two indexes on ({repeated}).")
        for index in table["indexes"]:
            missing = [c for c in index["columns"] if c not in cols]
            if missing:
                errors.append(f"{where}: index column {', '.join(missing)} does not exist.")
        for check in table["checks"]:
            if problem := name_error(check["name"]):
                errors.append(f"{where}: check name {check['name']} {problem}.")
            constraint_names.append(check["name"])
            if problem := expression_error(check["expression"], set(cols)):
                errors.append(f"{where}: check {check['name']} {problem}.")
    for name in duplicates(constraint_names):
        errors.append(f"Duplicate check name: {name}.")

    stored = {norm(t["entity"]) for t in tables}
    for entity in entities:
        if norm(entity["name"]) not in stored:
            errors.append(f"Entity {entity['name']} has no table.")

    for rel in content.get("relationships", []):
        label = f"Relationship {rel['from_table']} -> {rel['to_table']}"
        missing = [t for t in (rel["from_table"], rel["to_table"]) if t not in by_name]
        if missing:
            errors.append(f"{label}: table {', '.join(missing)} does not exist.")
            continue
        if rel["cardinality"] == "many_to_many":
            junction = any(
                {rel["from_table"], rel["to_table"]} <= {fk["references_table"] for fk in t["foreign_keys"]}
                for t in tables if t["name"] not in (rel["from_table"], rel["to_table"])
            )
            if not junction:
                errors.append(f"{label}: a many-to-many relationship needs a junction table with foreign keys to both.")

    errors += check_mermaid(content.get("er_diagram", ""), "erDiagram", "ER diagram")
    errors += check_codes({"entity": entities, "table": tables}, content.get("uncovered_requirements", []), active, to_cover)
    return errors
