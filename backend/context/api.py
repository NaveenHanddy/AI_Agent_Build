"""Project context endpoints (docs/API.md, task 18). Access goes through projects.access and
context.access: 404 for non-members, 403 for a role too low."""
from datetime import datetime
from typing import Literal, Optional

from ninja import Router, Schema, Status
from ninja.errors import HttpError
from pydantic import Field

from config.schemas import ErrorOut
from context.access import get_entry_for_user
from context.models import ContextEntry
from context.services import CONTENT_MAX, TITLE_MAX, ContextError, add_entry, update_entry
from projects.access import Role, get_membership
from projects.schemas import UserRef

router = Router(tags=["context"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}


class ContextIn(Schema):
    kind: Literal["standard", "technology"]
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    content: str = Field(min_length=1, max_length=CONTENT_MAX)


class ContextPatch(Schema):
    title: Optional[str] = Field(default=None, min_length=1, max_length=TITLE_MAX)
    content: Optional[str] = Field(default=None, min_length=1, max_length=CONTENT_MAX)
    active: Optional[bool] = None


class ContextOut(Schema):
    id: int
    project_id: int
    kind: str
    title: str
    content: str
    active: bool
    source_requirement_version_id: Optional[int]
    created_by: Optional[UserRef]
    created_at: datetime
    updated_at: datetime


def _run(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except ContextError as exc:
        raise HttpError(exc.status, exc.message) from None


@router.get("/projects/{int:project_id}/context", response={200: list[ContextOut], **ERRORS})
def list_context(request, project_id: int, include_inactive: bool = False):
    """The project's context entries: active ones, or all with `include_inactive=true`."""
    get_membership(request.auth, project_id)
    entries = ContextEntry.objects.filter(project_id=project_id).select_related("created_by")
    if not include_inactive:
        entries = entries.filter(active=True)
    return Status(200, list(entries))


@router.post("/projects/{int:project_id}/context", response={201: ContextOut, **ERRORS})
def create_context(request, project_id: int, data: ContextIn):
    """Add a standard or a technology choice (owner or editor)."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    entry = _run(add_entry, membership.project, request.auth, data.kind, data.title, data.content)
    return Status(201, entry)


@router.patch("/context/{int:entry_id}", response={200: ContextOut, **ERRORS})
def patch_context(request, entry_id: int, data: ContextPatch):
    """Change an entry's title or content, or switch it on or off (owner or editor)."""
    entry = get_entry_for_user(request.auth, entry_id, Role.EDITOR)
    return Status(200, _run(update_entry, entry, request.auth, data.title, data.content, data.active))


@router.delete("/context/{int:entry_id}", response={200: ContextOut, **ERRORS})
def delete_context(request, entry_id: int):
    """Deactivate an entry (owner or editor). Entries are kept so history stays readable."""
    entry = get_entry_for_user(request.auth, entry_id, Role.EDITOR)
    return Status(200, _run(update_entry, entry, request.auth, active=False))
