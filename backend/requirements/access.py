from projects.access import Role, get_membership
from requirements.models import RequirementVersion
from ninja.errors import HttpError


def get_version_for_user(user, version_id: int, min_role: str = Role.VIEWER) -> RequirementVersion:
    """A version the user may access, or 404 (missing or no access) / 403 (role too low)."""
    project_id = (
        RequirementVersion.objects.filter(pk=version_id).values_list("project_id", flat=True).first()
    )
    if project_id is None:
        raise HttpError(404, "Not found.")
    get_membership(user, project_id, min_role)
    return RequirementVersion.objects.select_related("created_by").get(pk=version_id)
