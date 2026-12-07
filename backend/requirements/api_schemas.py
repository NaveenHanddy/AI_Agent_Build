from datetime import datetime
from typing import Optional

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
    metric: str
    target: str
    unit: str


class RequirementFileOut(Schema):
    id: int
    project_id: int
    name: str = Field(alias="original_name")
    content_type: str
    size_bytes: int
    sha256: str
    characters: int
    requirement_id: int = Field(alias="extracted_input_id")
    uploaded_by: UserRef
    created_at: datetime


class RequirementFileUploadOut(Schema):
    file: RequirementFileOut
    requirement: RequirementOut


class VersionSummaryOut(Schema):
    id: int
    project_id: int
    number: int
    status: str
    source_input_id: int
    based_on_id: Optional[int]
    approval: Optional["ApprovalOut"]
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
    based_on_id: Optional[int]
    approval: Optional["ApprovalOut"]
    changes: Optional["ChangesOut"]
    content: dict
    items: list[ItemOut]
    created_by: UserRef
    created_at: datetime
    updated_at: datetime


class ApprovalOut(Schema):
    user: UserRef
    decision: str
    comment: str
    created_at: datetime


class ChangesOut(Schema):
    based_on_number: int
    added: list[str]
    removed: list[str]
    changed: list[str]


class VersionEditIn(Schema):
    content: dict
    items: list[dict]
    updated_at: Optional[datetime] = Field(
        default=None, description="The version's updated_at when you loaded it; 409 if it changed since."
    )


class ApproveIn(Schema):
    comment: str = Field(default="", max_length=5000)


class SrsOut(Schema):
    version_id: int
    number: int
    status: str
    markdown: str


VersionSummaryOut.model_rebuild()
VersionOut.model_rebuild()
