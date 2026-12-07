from ninja.errors import HttpError

from context.models import ContextEntry
from projects.access import Role, get_membership


def get_entry_for_user(user, entry_id: int, min_role: str = Role.VIEWER) -> ContextEntry:
    """A context entry the user may access, or 404 (missing or no access) / 403 (role too low)."""
    project_id = ContextEntry.objects.filter(pk=entry_id).values_list("project_id", flat=True).first()
    if project_id is None:
        raise HttpError(404, "Not found.")
    get_membership(user, project_id, min_role)
    return ContextEntry.objects.select_related("created_by", "project").get(pk=entry_id)
