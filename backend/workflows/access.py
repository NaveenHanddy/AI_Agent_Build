from ninja.errors import HttpError

from projects.access import Role, get_membership
from workflows.models import WorkflowRun


def get_workflow_for_user(user, run_id: int, min_role: str = Role.VIEWER) -> WorkflowRun:
    """A workflow run the user may access, or 404 (missing or no access) / 403 (role too low)."""
    project_id = WorkflowRun.objects.filter(pk=run_id).values_list("project_id", flat=True).first()
    if project_id is None:
        raise HttpError(404, "Not found.")
    get_membership(user, project_id, min_role)
    return WorkflowRun.objects.select_related("created_by").get(pk=run_id)
