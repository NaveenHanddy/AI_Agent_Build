from datetime import datetime

from ninja import Schema
from pydantic import Field

from projects.schemas import UserRef


class RequirementIn(Schema):
    text: str = Field(description="Requirement text. Stored exactly as sent and never edited.")


class RequirementOut(Schema):
    id: int
    project_id: int
    text: str
    created_by: UserRef
    created_at: datetime


class ItemOut(Schema):
    code: str
    type: str
    module: str
    title: str
    description: str
    priority: str
    source: str
    status: str
    acceptance_criteria: list[str]


class VersionSummaryOut(Schema):
    id: int
    project_id: int
    number: int
    status: str
    source_input_id: int
    item_count: int
    created_by: UserRef
    created_at: datetime
    updated_at: datetime


class VersionOut(Schema):
    id: int
    project_id: int
    number: int
    status: str
    source_input_id: int
    content: dict
    items: list[ItemOut]
    created_by: UserRef
    created_at: datetime
    updated_at: datetime
