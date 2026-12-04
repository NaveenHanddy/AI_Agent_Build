"""GET /projects/{id}/audit: the project's activity, for owners (docs/API.md)."""
from datetime import datetime
from typing import Optional

from ninja import Query, Router, Schema, Status

from audit.models import AuditLog
from config.schemas import ErrorOut
from projects.access import Role, get_membership
from projects.schemas import UserRef

router = Router(tags=["audit"])

PAGE_SIZE = 100


class AuditEntryOut(Schema):
    id: int
    action: str
    user: Optional[UserRef]
    details: dict
    created_at: datetime


class AuditPageOut(Schema):
    entries: list[AuditEntryOut]
    next_before: Optional[int]


@router.get(
    "/projects/{int:project_id}/audit",
    response={200: AuditPageOut, 401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 422: ErrorOut},
)
def project_audit(request, project_id: int, before: Optional[int] = Query(None, ge=1)):
    """Newest first, 100 per page. Pass `before=<next_before>` for the next page."""
    get_membership(request.auth, project_id, Role.OWNER)
    entries = AuditLog.objects.filter(project_id=project_id).select_related("user")
    if before:
        entries = entries.filter(id__lt=before)
    page = list(entries.order_by("-id")[: PAGE_SIZE + 1])
    has_more = len(page) > PAGE_SIZE
    page = page[:PAGE_SIZE]
    return Status(200, {"entries": page, "next_before": page[-1].id if has_more else None})
