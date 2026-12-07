"""Design version endpoints (docs/API.md, tasks 20 and 21). Access goes through projects.access
and designs.access: 404 for non-members, 403 for a role too low."""
import re
from datetime import datetime
from typing import Literal, Optional

from django.http import HttpResponse
from django.utils.http import content_disposition_header
from ninja import Router, Schema, Status
from ninja.errors import HttpError
from pydantic import Field

from config.schemas import ErrorOut
from designs.access import get_design_for_user
from designs.models import DesignVersion
from designs.sql import build_sql
from designs.services import DesignError, approve_design, edit_design, latest_decision, reject_design, stale_reason
from projects.access import Role, get_membership
from projects.schemas import UserRef

router = Router(tags=["designs"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}
MAX_ERRORS_SHOWN = 10


class DecisionOut(Schema):
    user: UserRef
    decision: str
    comment: str
    created_at: datetime


class DesignSummaryOut(Schema):
    id: int
    project_id: int
    kind: str
    number: int
    status: str
    requirement_version_id: int
    requirement_version_number: int
    architecture_version_id: Optional[int]
    based_on_id: Optional[int]
    execution_id: Optional[int]
    stale_sections: list
    created_by: UserRef
    created_at: datetime
    updated_at: datetime


class DesignOut(DesignSummaryOut):
    content: dict
    latest_decision: Optional[DecisionOut]
    can_approve: bool
    approve_blocked_reason: Optional[str]
    prompt_version: str
    model: str


class DesignEditIn(Schema):
    content: dict
    updated_at: Optional[datetime] = None


class DecideIn(Schema):
    comment: str = Field(default="", max_length=5000)


def _summary(version: DesignVersion) -> dict:
    return {
        "id": version.id, "project_id": version.project_id, "kind": version.kind, "number": version.number,
        "status": version.status, "requirement_version_id": version.requirement_version_id,
        "requirement_version_number": version.requirement_version.number,
        "architecture_version_id": version.architecture_version_id, "based_on_id": version.based_on_id,
        "execution_id": version.execution_id, "stale_sections": version.stale_sections or [],
        "created_by": version.created_by, "created_at": version.created_at, "updated_at": version.updated_at,
    }


def _design_out(version: DesignVersion) -> dict:
    reason = stale_reason(version) if version.status == DesignVersion.Status.DRAFT else None
    decision = latest_decision(version)
    execution = version.execution
    return {
        **_summary(version),
        "content": version.content,
        "latest_decision": decision,
        "can_approve": version.status == DesignVersion.Status.DRAFT and reason is None,
        "approve_blocked_reason": reason,
        "prompt_version": execution.prompt_version if execution else "",
        "model": execution.model if execution else "",
    }


def _raise(exc: DesignError):
    details = [e for e in exc.errors if e != exc.message][:MAX_ERRORS_SHOWN]
    raise HttpError(exc.status, exc.message + (" " + "; ".join(details) if details else ""))


@router.get("/projects/{int:project_id}/designs", response={200: list[DesignSummaryOut], **ERRORS})
def list_designs(request, project_id: int, kind: Optional[Literal["architecture", "database"]] = None):
    """Design versions of the project, newest first, optionally of one kind."""
    get_membership(request.auth, project_id)
    versions = DesignVersion.objects.filter(project_id=project_id).select_related("created_by", "requirement_version")
    if kind:
        versions = versions.filter(kind=kind)
    return Status(200, [_summary(v) for v in versions.order_by("-created_at", "-id")])


@router.get("/designs/{int:design_id}", response={200: DesignOut, **ERRORS})
def get_design(request, design_id: int):
    return Status(200, _design_out(get_design_for_user(request.auth, design_id)))


@router.patch("/designs/{int:design_id}", response={200: DesignOut, 201: DesignOut, **ERRORS})
def patch_design(request, design_id: int, data: DesignEditIn):
    """Edit (owner or editor): a draft in place (200); an approved design makes a new draft (201).
    Send `updated_at` from the version you read: 409 if someone changed it since."""
    version = get_design_for_user(request.auth, design_id, Role.EDITOR)
    try:
        saved, created = edit_design(version, data.content, request.auth, data.updated_at)
    except DesignError as exc:
        _raise(exc)
    return Status(201 if created else 200, _design_out(get_design_for_user(request.auth, saved.id)))


@router.get("/designs/{int:design_id}/sql", response={200: None, **ERRORS})
def design_sql(request, design_id: int):
    """The PostgreSQL DDL script of a database design, as an attachment. Generated from the
    validated tables; never run by the platform."""
    version = get_design_for_user(request.auth, design_id)
    if version.kind != DesignVersion.Kind.DATABASE:
        raise HttpError(422, "Only database designs have an SQL script.")
    name = re.sub(r"[^\w-]+", "_", version.project.name).strip("_") or "project"
    suffix = "" if version.status == DesignVersion.Status.APPROVED else "-draft"
    response = HttpResponse(build_sql(version), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = content_disposition_header(True, f"{name}-database-v{version.number}{suffix}.sql")
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Cache-Control"] = "private, no-store"
    return response


@router.post("/designs/{int:design_id}/approve", response={200: DesignOut, **ERRORS})
def approve(request, design_id: int, data: DecideIn):
    """Approve a draft (owner only). A workflow waiting on it continues."""
    version = get_design_for_user(request.auth, design_id, Role.OWNER)
    try:
        approve_design(version, request.auth, data.comment)
    except DesignError as exc:
        _raise(exc)
    return Status(200, _design_out(get_design_for_user(request.auth, design_id)))


@router.post("/designs/{int:design_id}/reject", response={200: DesignOut, **ERRORS})
def reject(request, design_id: int, data: DecideIn):
    """Reject a draft (owner only). A workflow waiting on it is cancelled."""
    version = get_design_for_user(request.auth, design_id, Role.OWNER)
    try:
        reject_design(version, request.auth, data.comment)
    except DesignError as exc:
        _raise(exc)
    return Status(200, _design_out(get_design_for_user(request.auth, design_id)))
