from ninja.errors import HttpError

from agents.models import AgentExecution
from projects.access import Role, get_membership


def get_execution_for_user(user, execution_id: int, min_role: str = Role.VIEWER) -> AgentExecution:
    """A run the user may access, or 404 (missing or no access) / 403 (role too low)."""
    project_id = (
        AgentExecution.objects.filter(pk=execution_id).values_list("project_id", flat=True).first()
    )
    if project_id is None:
        raise HttpError(404, "Not found.")
    get_membership(user, project_id, min_role)
    return AgentExecution.objects.select_related("created_by", "project").get(pk=execution_id)
