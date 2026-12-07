from ninja.errors import HttpError

from designs.models import DesignVersion
from projects.access import Role, get_membership


def get_design_for_user(user, design_id: int, min_role: str = Role.VIEWER) -> DesignVersion:
    """A design version the user may access, or 404 (missing or no access) / 403 (role too low)."""
    project_id = DesignVersion.objects.filter(pk=design_id).values_list("project_id", flat=True).first()
    if project_id is None:
        raise HttpError(404, "Not found.")
    get_membership(user, project_id, min_role)
    return DesignVersion.objects.select_related("created_by", "project", "requirement_version").get(pk=design_id)
