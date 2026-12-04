"""Requirement input and version endpoints (docs/API.md). Access goes through
projects.access / requirements.access: 404 for non-members, 403 for a role too low."""
from django.db.models import Count, Q
from ninja import Router, Status
from ninja.errors import HttpError

from config.schemas import ErrorOut
from projects.access import Role, get_membership
from requirements.access import get_version_for_user
from requirements.api_schemas import (
    ApproveIn,
    RequirementIn,
    RequirementOut,
    SrsOut,
    VersionEditIn,
    VersionOut,
    VersionSummaryOut,
)
from requirements.models import RequirementVersion, SrsDocument
from requirements.services import (
    RequirementError,
    approve_version,
    change_summary,
    edit_version,
    latest_approval,
    submit_requirement,
)
from requirements.srs import build_srs

router = Router(tags=["requirements"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}
MAX_ERRORS_SHOWN = 10


def _raise(exc: RequirementError):
    details = [e for e in exc.errors if e != exc.message][:MAX_ERRORS_SHOWN]
    message = exc.message + (" " + "; ".join(details) if details else "")
    raise HttpError(exc.status, message)


def _approval_out(version):
    approval = latest_approval(version)
    if approval is None:
        return None
    return {
        "user": approval.user,
        "decision": approval.decision,
        "comment": approval.comment,
        "created_at": approval.created_at,
    }


def _version_out(version: RequirementVersion) -> dict:
    return {
        "id": version.id,
        "project_id": version.project_id,
        "number": version.number,
        "status": version.status,
        "source_input_id": version.source_input_id,
        "based_on_id": version.based_on_id,
        "approval": _approval_out(version),
        "changes": change_summary(version),
        "content": version.content,
        "items": list(version.items.all()),
        "created_by": version.created_by,
        "created_at": version.created_at,
        "updated_at": version.updated_at,
    }


@router.post("/projects/{int:project_id}/requirements", response={201: RequirementOut, **ERRORS})
def create_requirement(request, project_id: int, data: RequirementIn):
    """Submit raw requirement text (owner or editor)."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    try:
        requirement = submit_requirement(membership.project, request.auth, data.text)
    except RequirementError as exc:
        _raise(exc)
    return Status(
        201,
        {
            "id": requirement.id,
            "project_id": requirement.project_id,
            "text": requirement.raw_text,
            "created_by": requirement.created_by,
            "created_at": requirement.created_at,
        },
    )


@router.get("/projects/{int:project_id}/versions", response={200: list[VersionSummaryOut], **ERRORS})
def list_versions(request, project_id: int):
    """All versions of the project, newest first."""
    get_membership(request.auth, project_id)
    versions = list(
        RequirementVersion.objects.filter(project_id=project_id)
        .select_related("created_by")
        .annotate(item_count=Count("items", filter=Q(items__status="active")))
        .order_by("-number")
    )
    for version in versions:
        version.approval = _approval_out(version)
    return Status(200, versions)


@router.get("/versions/{int:version_id}", response={200: VersionOut, **ERRORS})
def get_version(request, version_id: int):
    """A version with its items in order. Removed items are included with status 'removed'."""
    return Status(200, _version_out(get_version_for_user(request.auth, version_id)))


@router.patch("/versions/{int:version_id}", response={200: VersionOut, 201: VersionOut, **ERRORS})
def update_version(request, version_id: int, data: VersionEditIn):
    """Edit a version (owner or editor) by sending its full content and items.

    A draft is changed in place (200). An approved version is never changed: the edit is
    saved as a new draft based on it (201). Existing items keep their `code`; items without
    one are new. Items left out are kept with status `removed`.
    """
    version = get_version_for_user(request.auth, version_id, Role.EDITOR)
    try:
        saved, created = edit_version(
            version, {"content": data.content, "items": data.items}, request.auth, data.updated_at
        )
    except RequirementError as exc:
        _raise(exc)
    saved.refresh_from_db()
    return Status(201 if created else 200, _version_out(saved))


@router.post("/versions/{int:version_id}/approve", response={200: VersionOut, **ERRORS})
def approve(request, version_id: int, data: ApproveIn):
    """Approve a draft (owner only). Its SRS is saved and the version becomes read-only."""
    version = get_version_for_user(request.auth, version_id, Role.OWNER)
    try:
        approved = approve_version(version, request.auth, data.comment)
    except RequirementError as exc:
        _raise(exc)
    return Status(200, _version_out(approved))


@router.get("/versions/{int:version_id}/srs", response={200: SrsOut, **ERRORS})
def get_srs(request, version_id: int):
    """SRS markdown: the stored document for an approved version, a fresh render for a draft."""
    version = get_version_for_user(request.auth, version_id)
    stored = SrsDocument.objects.filter(version=version).first()
    markdown = stored.markdown if stored else build_srs(version)
    return Status(
        200, {"version_id": version.id, "number": version.number, "status": version.status, "markdown": markdown}
    )
