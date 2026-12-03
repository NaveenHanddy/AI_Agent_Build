"""Project access control. Every query for project data goes through these helpers.

Rules (docs/SECURITY.md, docs/API.md):
- Only members can see a project. Anyone else gets 404, exactly as if it did not exist.
- Roles rank viewer < editor < owner. A member without the required role gets 403.
"""
from django.db.models import OuterRef, QuerySet, Subquery
from ninja.errors import HttpError

from projects.models import Project, ProjectMember

Role = ProjectMember.Role

ROLE_RANK = {Role.VIEWER: 1, Role.EDITOR: 2, Role.OWNER: 3}


def projects_for_user(user) -> QuerySet[Project]:
    """Projects the user is a member of, each annotated with the user's `role`."""
    if not user.is_authenticated:
        return Project.objects.none()
    role = ProjectMember.objects.filter(project=OuterRef("pk"), user=user).values("role")[:1]
    return Project.objects.filter(members__user=user).annotate(role=Subquery(role))


def get_membership(user, project_id: int, min_role: str = Role.VIEWER) -> ProjectMember:
    """Return the user's membership of a project, or raise 404 (no access) or 403 (role too low)."""
    if not user.is_authenticated:
        raise HttpError(404, "Not found.")
    membership = (
        ProjectMember.objects.select_related("project", "project__owner")
        .filter(project_id=project_id, user=user)
        .first()
    )
    if membership is None:
        raise HttpError(404, "Not found.")
    if ROLE_RANK[membership.role] < ROLE_RANK[min_role]:
        raise HttpError(403, f"This action requires the {min_role} role.")
    return membership
