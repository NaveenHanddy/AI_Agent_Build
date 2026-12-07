"""Output schema of the Database Design Agent (docs/DESIGN_AGENTS.md, `DatabaseOutput`).
Agent output and edits are both validated with it, then by designs.database_checks."""
from typing import Literal

from pydantic import Field

from agents.design_agent.schemas import CODE_LIST, ID_FIELD, Named, OpenQuestion, Strict, Uncovered

NAME = Field(min_length=1, max_length=63, description="lower_snake_case identifier.")


class Column(Strict):
    name: str = NAME
    type: str = Field(min_length=1, max_length=30, description="bigint, integer, smallint, boolean, text, varchar(n), numeric(p,s), date, timestamptz, uuid, jsonb or bytea.")
    nullable: bool = True
    default: str = Field(default="", max_length=100, description="A literal, now(), current_date or gen_random_uuid(); empty for none.")
    unique: bool = False
    description: str = Field(default="", max_length=1000)


class ForeignKey(Strict):
    columns: list[str] = Field(min_length=1, max_length=10)
    references_table: str = NAME
    references_columns: list[str] = Field(min_length=1, max_length=10)
    on_delete: Literal["cascade", "restrict", "set_null"] = "restrict"


class Index(Strict):
    columns: list[str] = Field(min_length=1, max_length=10)
    unique: bool = False


class CheckConstraint(Strict):
    name: str = NAME
    expression: str = Field(min_length=1, max_length=500)


class Entity(Named):
    id: str = ID_FIELD
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    requirement_codes: list[str] = CODE_LIST


class Table(Named):
    id: str = ID_FIELD
    name: str = NAME
    entity: str = Field(min_length=1, max_length=200, description="The name of the entity it stores.")
    description: str = Field(default="", max_length=3000)
    columns: list[Column] = Field(min_length=1, max_length=200)
    primary_key: list[str] = Field(default_factory=list, max_length=10)
    foreign_keys: list[ForeignKey] = Field(default_factory=list, max_length=50)
    indexes: list[Index] = Field(default_factory=list, max_length=50)
    checks: list[CheckConstraint] = Field(default_factory=list, max_length=50)
    requirement_codes: list[str] = CODE_LIST


class Relationship(Strict):
    from_table: str = NAME
    to_table: str = NAME
    cardinality: Literal["one_to_one", "one_to_many", "many_to_many"]
    description: str = Field(default="", max_length=1000)


class DatabaseOutput(Strict):
    overview: str = Field(default="", max_length=5000)
    entities: list[Entity] = Field(min_length=1, max_length=200)
    tables: list[Table] = Field(min_length=1, max_length=200)
    relationships: list[Relationship] = Field(default_factory=list, max_length=500)
    er_diagram: str = Field(min_length=1, max_length=20000, description="Mermaid erDiagram text.")
    uncovered_requirements: list[Uncovered] = Field(default_factory=list, max_length=500)
    open_questions: list[OpenQuestion] = Field(default_factory=list, max_length=50)
