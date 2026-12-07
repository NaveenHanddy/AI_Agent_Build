"""The Database Design Agent's evaluation set (task 25, AR-01). Cases are in
agents/evals/cases/database_design/ and each holds a fixed, valid architecture; shared design
checks are in agents.evals.design."""
from pydantic import Field

from agents.database_agent.agent import SPEC
from agents.evals.checks import matches
from agents.evals.design import DatabaseCase, KeywordSpec, Spec, keyword_check, register_design_agent
from agents.evals.registry import register_check

AGENT = SPEC.agent


class ForeignKeySpec(Spec):
    """A table whose name matches `from_table` has a foreign key to one matching `to_table`."""

    from_table: list[str] = Field(min_length=1)
    to_table: list[str] = Field(min_length=1)

    def detail(self):
        return f"{self.from_table[0]} -> {self.to_table[0]}"


class UniqueSpec(Spec):
    """In a table matching `table`, a column matching `column` is unique (the column's flag or a
    unique index that includes it; a primary key does not count)."""

    table: list[str] = Field(min_length=1)
    column: list[str] = Field(min_length=1)

    def detail(self):
        return f"{self.table[0]}.{self.column[0]}"


class ColumnSpec(Spec):
    """Every table named in `tables` (exact names; every table when empty) has a column matching
    `column`. Naming the tables leaves junction and lookup tables out. List the singular and
    plural spellings: only the tables that exist are checked, and at least one must."""

    column: list[str] = Field(min_length=1)
    tables: list[str] = Field(default_factory=list)

    def detail(self):
        return f"{', '.join(self.tables[:2]) or 'every table'}: {self.column[0]}"


def _named(tables: list[dict], keywords: list[str]) -> list[dict]:
    return [t for t in tables if matches(t["name"].lower(), keywords)]


register_check(AGENT, "has_table", "no_table", spec=KeywordSpec)(
    keyword_check("tables", ("name", "entity", "description"), "table")
)
register_check(AGENT, "has_entity", "no_entity", spec=KeywordSpec)(
    keyword_check("entities", ("name", "description"), "entity")
)


@register_check(AGENT, "foreign_key", spec=ForeignKeySpec)
def foreign_key(check: ForeignKeySpec, output: dict) -> tuple[bool, str]:
    tables = output.get("tables", [])
    sources, targets = _named(tables, check.from_table), {t["name"] for t in _named(tables, check.to_table)}
    if not sources:
        return False, "no table matches from_table"
    if not targets:
        return False, "no table matches to_table"
    found = [
        f"{t['name']} -> {fk['references_table']}" for t in sources for fk in t.get("foreign_keys", [])
        if fk["references_table"] in targets
    ]
    return bool(found), f"found: {', '.join(found[:3])}" if found else "no such foreign key"


@register_check(AGENT, "unique", spec=UniqueSpec)
def unique(check: UniqueSpec, output: dict) -> tuple[bool, str]:
    tables = _named(output.get("tables", []), check.table)
    if not tables:
        return False, "no table matches"
    for table in tables:
        for column in table["columns"]:
            if not matches(column["name"].lower(), check.column):
                continue
            if column.get("unique") or any(
                index.get("unique") and column["name"] in index["columns"] for index in table.get("indexes", [])
            ):
                return True, f"{table['name']}.{column['name']} is unique"
    return False, "no matching unique column or unique index"


@register_check(AGENT, "has_column", spec=ColumnSpec)
def has_column(check: ColumnSpec, output: dict) -> tuple[bool, str]:
    tables = output.get("tables", [])
    chosen = [t for t in tables if t["name"] in check.tables] if check.tables else tables
    if not chosen:
        return False, "none of the named tables exists"
    missing = [t["name"] for t in chosen if not any(matches(c["name"].lower(), check.column) for c in t["columns"])]
    return not missing, f"missing in: {', '.join(missing[:3])}" if missing else f"all {len(chosen)} table(s) have it"


register_design_agent(SPEC, DatabaseCase, sections={"entities": "entities", "tables": "tables"})
