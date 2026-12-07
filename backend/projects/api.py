"""Project and member endpoints, mounted at /api/projects (docs/API.md).

All access goes through projects.access: non-members get 404, members without the
required role get 403.
"""
from typing import Literal, Optional

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from audit.services import record
from ninja import Query, Router, Status
from ninja.errors import HttpError

from config.schemas import ErrorOut
from projects.access import Role, get_membership, projects_for_user
from projects.models import Project, ProjectMember
from projects.schemas import MemberIn, MemberOut, MemberPatch, ProjectIn, ProjectOut, ProjectPatch

router = Router(tags=["projects"])

User = get_user_model()

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}
OWNER_FIELDS = {"status", "major_change_files", "major_change_lines"}


def _project_out(project: Project, role: str) -> dict:
    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "status": project.status,
        "owner": project.owner,
        "role": role,
        "mode": project.mode,
        "major_change_files": project.major_change_files,
        "major_change_lines": project.major_change_lines,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


# --- Projects -------------------------------------------------------------------------


@router.get("", response={200: list[ProjectOut], **ERRORS})
def list_projects(request, status: Optional[Literal["active", "archived"]] = Query(None)):
    """Projects the current user is a member of, most recently updated first."""
    projects = projects_for_user(request.auth).select_related("owner")
    if status:
        projects = projects.filter(status=status)
    return Status(200, [_project_out(p, p.role) for p in projects])


@router.post("", response={201: ProjectOut, **ERRORS})
def create_project(request, data: ProjectIn):
    with transaction.atomic():
        project = Project.objects.create(
            name=data.name, description=data.description, owner=request.auth
        )
        ProjectMember.objects.create(project=project, user=request.auth, role=Role.OWNER)
        record("project.created", user=request.auth, project=project)
    return Status(201, _project_out(project, Role.OWNER))


@router.get("/{int:project_id}", response={200: ProjectOut, **ERRORS})
def get_project(request, project_id: int):
    membership = get_membership(request.auth, project_id)
    return Status(200, _project_out(membership.project, membership.role))


@router.patch("/{int:project_id}", response={200: ProjectOut, **ERRORS})
def update_project(request, project_id: int, data: ProjectPatch):
    """Edit name, description or mode (owner, editor). Archive or restore with `status`, and set
    the major-change thresholds (owner only)."""
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HttpError(422, "Nothing to update.")
    if any(changes.get(field) is None for field in changes):
        raise HttpError(422, "Fields cannot be null.")

    min_role = Role.OWNER if OWNER_FIELDS & changes.keys() else Role.EDITOR
    membership = get_membership(request.auth, project_id, min_role)
    project = membership.project

    final_status = changes.get("status", project.status)
    edits_content = bool(changes.keys() - {"status"})
    if edits_content and final_status == Project.Status.ARCHIVED:
        raise HttpError(409, "Archived projects cannot be edited. Restore the project first.")

    old_status = project.status
    for field, value in changes.items():
        setattr(project, field, value)
    with transaction.atomic():
        project.save(update_fields=[*changes.keys(), "updated_at"])
        fields = sorted(changes.keys() - {"status"})
        if fields:
            record("project.updated", user=request.auth, project=project, fields=fields)
        if project.status != old_status:
            action = "project.archived" if project.status == Project.Status.ARCHIVED else "project.restored"
            record(action, user=request.auth, project=project)
    return Status(200, _project_out(project, membership.role))


# --- Members --------------------------------------------------------------------------


@router.get("/{int:project_id}/members", response={200: list[MemberOut], **ERRORS})
def list_members(request, project_id: int):
    get_membership(request.auth, project_id)
    members = ProjectMember.objects.filter(project_id=project_id).select_related("user")
    return Status(200, list(members))


@router.post("/{int:project_id}/members", response={201: MemberOut, **ERRORS})
def add_member(request, project_id: int, data: MemberIn):
    """Owner only. The owner role is not assignable: each project has exactly one owner."""
    get_membership(request.auth, project_id, Role.OWNER)
    user = User.objects.filter(username__iexact=data.username.strip(), is_active=True).first()
    if user is None:
        raise HttpError(404, "User not found.")
    try:
        with transaction.atomic():
            member = ProjectMember.objects.create(project_id=project_id, user=user, role=data.role)
            record(
                "member.added", user=request.auth, project=member.project,
                member_id=user.id, member=user.username, role=data.role,
            )
    except IntegrityError:
        raise HttpError(409, "That user is already a member of this project.")
    return Status(201, member)


def _target_member(project_id: int, user_id: int) -> ProjectMember:
    member = (
        ProjectMember.objects.select_related("user")
        .filter(project_id=project_id, user_id=user_id)
        .first()
    )
    if member is None:
        raise HttpError(404, "Not found.")
    if member.role == Role.OWNER:
        raise HttpError(409, "The project owner cannot be changed or removed.")
    return member


@router.patch("/{int:project_id}/members/{int:user_id}", response={200: MemberOut, **ERRORS})
def update_member(request, project_id: int, user_id: int, data: MemberPatch):
    get_membership(request.auth, project_id, Role.OWNER)
    member = _target_member(project_id, user_id)
    old_role = member.role
    member.role = data.role
    with transaction.atomic():
        member.save(update_fields=["role", "updated_at"])
        if old_role != data.role:
            record(
                "member.role_changed", user=request.auth, project=member.project,
                member_id=member.user_id, member=member.user.username, **{"from": old_role, "to": data.role},
            )
    return Status(200, member)


@router.delete("/{int:project_id}/members/{int:user_id}", response={204: None, **ERRORS})
def remove_member(request, project_id: int, user_id: int):
    membership = get_membership(request.auth, project_id, Role.OWNER)
    member = _target_member(project_id, user_id)
    with transaction.atomic():
        member.delete()
        record(
            "member.removed", user=request.auth, project=membership.project,
            member_id=member.user_id, member=member.user.username, role=member.role,
        )
    return Status(204, None)
