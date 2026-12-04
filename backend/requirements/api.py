"""Requirement input and version endpoints (docs/API.md). Access goes through
projects.access / requirements.access: 404 for non-members, 403 for a role too low."""
from django.db.models import Count, Q
from ninja import Router, Status
from ninja.errors import HttpError

from config.schemas import ErrorOut
from projects.access import Role, get_membership
from requirements.access import get_version_for_user
from requirements.api_schemas import RequirementIn, RequirementOut, VersionOut, VersionSummaryOut
from requirements.models import RequirementVersion
from requirements.services import RequirementError, submit_requirement

router = Router(tags=["requirements"])

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}


@router.post("/projects/{int:project_id}/requirements", response={201: RequirementOut, **ERRORS})
def create_requirement(request, project_id: int, data: RequirementIn):
    """Submit raw requirement text (owner or editor)."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    try:
        requirement = submit_requirement(membership.project, request.auth, data.text)
    except RequirementError as exc:
        raise HttpError(exc.status, exc.message)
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
    versions = (
        RequirementVersion.objects.filter(project_id=project_id)
        .select_related("created_by")
        .annotate(item_count=Count("items", filter=Q(items__status="active")))
        .order_by("-number")
    )
    return Status(200, list(versions))


@router.get("/versions/{int:version_id}", response={200: VersionOut, **ERRORS})
def get_version(request, version_id: int):
    """A version with its items in order. Removed items are included with status 'removed'."""
    version = get_version_for_user(request.auth, version_id)
    return Status(
        200,
        {
            "id": version.id,
            "project_id": version.project_id,
            "number": version.number,
            "status": version.status,
            "source_input_id": version.source_input_id,
            "content": version.content,
            "items": list(version.items.all()),
            "created_by": version.created_by,
            "created_at": version.created_at,
            "updated_at": version.updated_at,
        },
    )
