from datetime import datetime
from typing import Literal, Optional

from ninja import Schema
from pydantic import Field, field_validator

from projects.models import MAX_CHANGE_FILES, MAX_CHANGE_LINES


def _clean_name(value: Optional[str]) -> Optional[str]:
    if value is None:
        return value
    value = value.strip()
    if not value:
        raise ValueError("Name must not be blank.")
    return value


class ProjectIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)

    _name = field_validator("name")(_clean_name)


class ProjectPatch(Schema):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    status: Optional[Literal["active", "archived"]] = None
    mode: Optional[Literal["test_existing"]] = Field(default=None, description="Editors and owners; `build_new` comes later")
    major_change_files: Optional[int] = Field(
        default=None, ge=1, le=MAX_CHANGE_FILES, description="Owner only. More changed files than this needs approval"
    )
    major_change_lines: Optional[int] = Field(
        default=None, ge=1, le=MAX_CHANGE_LINES, description="Owner only. More changed lines than this needs approval"
    )

    _name = field_validator("name")(_clean_name)


class UserRef(Schema):
    id: int
    username: str


class ProjectOut(Schema):
    id: int
    name: str
    description: str
    status: str
    owner: UserRef
    role: str = Field(description="The current user's role in this project")
    mode: str
    major_change_files: int
    major_change_lines: int
    created_at: datetime
    updated_at: datetime


class MemberIn(Schema):
    username: str = Field(min_length=1, max_length=150)
    role: Literal["editor", "viewer"]


class MemberPatch(Schema):
    role: Literal["editor", "viewer"]


class MemberOut(Schema):
    user: UserRef
    role: str
    created_at: datetime
