"""Write audit log entries. Call inside the action's transaction, so an action that rolls
back leaves no entry."""
from typing import Optional

from audit.models import AuditLog


def record(action: str, user=None, project=None, **details) -> AuditLog:
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    return AuditLog.objects.create(
        action=action,
        user=user,
        project=project,
        details=details,
    )


def record_for_project_id(action: str, project_id: Optional[int], user=None, **details) -> AuditLog:
    return AuditLog.objects.create(action=action, user=user, project_id=project_id, details=details)
