"""Design versions (tasks 20 and 21): validation, saving agent output, edits, approval and
rejection. Callers check project access first (designs.access, projects.access).

Every save is validated by the kind's Pydantic schema and code checks (designs.checks), whether
it comes from an agent or an edit. Approved versions are read-only: editing one makes a new draft.
"""
from datetime import datetime
from typing import Optional

from django.db import transaction
from django.db.models import Max
from pydantic import ValidationError

from audit.services import record
from designs import checks, ids
from designs.models import DesignVersion
from projects.models import Project

Kind = DesignVersion.Kind
Status = DesignVersion.Status
# The workflow step that produces each kind (workflows.templates).
PRODUCING_TASK = {Kind.ARCHITECTURE: "architecture", Kind.DATABASE: "database"}


class DesignError(Exception):
    def __init__(self, message: str, errors: Optional[list[str]] = None, status: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or [message]
        self.status = status


def schema_for(kind: str):
    from agents.architecture_agent.schemas import ArchitectureOutput

    from agents.database_agent.schemas import DatabaseOutput

    schemas = {Kind.ARCHITECTURE: ArchitectureOutput, Kind.DATABASE: DatabaseOutput}
    if kind not in schemas:
        raise DesignError(f"Unknown design kind '{kind}'.")
    return schemas[kind]


def requirement_codes(requirement_version) -> tuple[set[str], set[str]]:
    """(active codes, codes that must be covered: active functional and non-functional)."""
    from requirements.models import RequirementItem

    items = list(requirement_version.items.filter(status=RequirementItem.Status.ACTIVE).values_list("code", "type"))
    active = {code for code, _ in items}
    to_cover = {code for code, t in items if t in (RequirementItem.Type.FUNCTIONAL, RequirementItem.Type.NON_FUNCTIONAL)}
    return active, to_cover


def validate_content(kind: str, content: dict, requirement_version, architecture_version=None) -> tuple[dict, list[str]]:
    """Schema, then code checks. Returns (normalised content, problems)."""
    active, to_cover = requirement_codes(requirement_version)
    architecture = architecture_version.content if architecture_version is not None else None
    return check_content(kind, content, active, to_cover, architecture)


def check_content(
    kind: str, content: dict, active: set[str], to_cover: set[str], architecture: Optional[dict] = None
) -> tuple[dict, list[str]]:
    """validate_content without saved rows: the requirement codes (active ones, and those that
    must be covered) and the architecture's content are given. The evaluation runner uses it."""
    try:
        data = schema_for(kind).model_validate(content).model_dump()
    except ValidationError as exc:
        return content, [f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors()]
    if kind == Kind.ARCHITECTURE:
        return data, checks.architecture_checks(data, active, to_cover)
    from designs.database_checks import database_checks

    return data, database_checks(data, active, to_cover, architecture)


def _all_contents(project_id: int, kind: str) -> list[dict]:
    return list(DesignVersion.objects.filter(project_id=project_id, kind=kind).values_list("content", flat=True))


def latest_design(project_id: int, kind: str, status: Optional[str] = None) -> Optional[DesignVersion]:
    versions = DesignVersion.objects.filter(project_id=project_id, kind=kind)
    if status:
        versions = versions.filter(status=status)
    return versions.order_by("-number").first()


def _next_number(project_id: int, kind: str) -> int:
    return (DesignVersion.objects.filter(project_id=project_id, kind=kind).aggregate(n=Max("number"))["n"] or 0) + 1


def create_design(
    *, project: Project, kind: str, content: dict, requirement_version, created_by, execution=None,
    based_on: Optional[DesignVersion] = None, architecture_version: Optional[DesignVersion] = None,
) -> DesignVersion:
    """Save agent output as a new draft. Ids from the model are replaced (designs.ids)."""
    data, errors = validate_content(kind, content, requirement_version, architecture_version)
    if errors:
        raise DesignError("The design is not valid.", errors)
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=project.pk)
        previous = based_on or latest_design(project.id, kind)
        data = ids.assign_from_model(data, kind, previous.content if previous else None, _all_contents(project.id, kind))
        return DesignVersion.objects.create(
            project=project, kind=kind, number=_next_number(project.id, kind), requirement_version=requirement_version,
            architecture_version=architecture_version, based_on=based_on, content=data, execution=execution,
            created_by=created_by,
        )


def _to_ms(value: datetime) -> datetime:
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def edit_design(version: DesignVersion, content: dict, user, expected_updated_at=None) -> tuple[DesignVersion, bool]:
    """A draft is changed in place; an approved design stays as it is and the edit becomes a new
    draft based on it. Returns (version, created_new_draft)."""
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=version.project_id)
        locked = DesignVersion.objects.select_for_update().get(pk=version.pk)
        if project.status == Project.Status.ARCHIVED:
            raise DesignError("Archived projects cannot be edited.", status=409)
        if expected_updated_at is not None and _to_ms(locked.updated_at) != _to_ms(expected_updated_at):
            raise DesignError("This design was changed by someone else. Reload it and try again.", status=409)
        data, errors = validate_content(locked.kind, content, locked.requirement_version, locked.architecture_version)
        if errors:
            raise DesignError("The design is not valid.", errors)
        data, id_errors = ids.assign_for_edit(data, locked.kind, locked.content, _all_contents(project.id, locked.kind))
        if id_errors:
            raise DesignError("The design is not valid.", id_errors)

        if locked.status == Status.APPROVED:
            draft = DesignVersion.objects.create(
                project=project, kind=locked.kind, number=_next_number(project.id, locked.kind),
                requirement_version=locked.requirement_version, architecture_version=locked.architecture_version,
                based_on=locked, content=data, created_by=user,
            )
            record("design.draft_created", user=user, project=project, design_id=draft.id, kind=draft.kind,
                   number=draft.number, based_on_number=locked.number)
            return draft, True
        locked.content = data
        locked.save(update_fields=["content", "updated_at"])
        record("design.edited", user=user, project=project, design_id=locked.id, kind=locked.kind, number=locked.number)
    return locked, False


def stale_reason(version: DesignVersion) -> Optional[str]:
    """Why this design may not be approved now, or None."""
    from context.services import latest_approved_requirements

    latest = latest_approved_requirements(version.project_id)
    if latest is None or latest.id != version.requirement_version_id:
        return "It was made from an older requirement version. Update the design first."
    if version.kind == Kind.DATABASE:
        architecture = latest_design(version.project_id, Kind.ARCHITECTURE, Status.APPROVED)
        if architecture is None or architecture.id != version.architecture_version_id:
            return "It was made from an older architecture. Update the design first."
    if version.stale_sections:
        return "It has sections marked out of date. Update the design first."
    return None


def _decide_gate(version: DesignVersion, approved: bool, user, comment: str) -> None:
    from workflows.services import decide_gate, waiting_gate_for

    gate = waiting_gate_for(version.project_id, PRODUCING_TASK[version.kind], "design_version_id", version.id)
    if gate is not None:
        decide_gate(gate, approved, user, comment)


def approve_design(version: DesignVersion, user, comment: str = "") -> DesignVersion:
    """Approve a draft (owner only). Records the approval, writes the project context, and
    releases the workflow gate waiting on it, in one transaction."""
    from context.services import record_design_approval
    from designs.stale import mark_database_for_architecture
    from requirements.models import Approval

    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=version.project_id)
        locked = DesignVersion.objects.select_for_update().get(pk=version.pk)
        if project.status == Project.Status.ARCHIVED:
            raise DesignError("Archived projects cannot approve designs.", status=409)
        if locked.status != Status.DRAFT:
            raise DesignError("This design is already approved.", status=409)
        reason = stale_reason(locked)
        if reason:
            raise DesignError(reason, status=409)
        _, errors = validate_content(locked.kind, locked.content, locked.requirement_version, locked.architecture_version)
        if errors:
            raise DesignError("The design is not valid.", errors)
        locked.status = Status.APPROVED
        locked.save(update_fields=["status", "updated_at"])
        Approval.objects.create(kind=locked.kind, design_version=locked, user=user,
                                decision=Approval.Decision.APPROVED, comment=comment.strip())
        record_design_approval(locked, user)
        if locked.kind == Kind.ARCHITECTURE:
            mark_database_for_architecture(locked)
        record("design.approved", user=user, project=project, design_id=locked.id, kind=locked.kind, number=locked.number)
        _decide_gate(locked, True, user, comment)
    return locked


def reject_design(version: DesignVersion, user, comment: str = "") -> DesignVersion:
    """Reject a draft (owner only). It stays a draft; a workflow waiting on it is cancelled."""
    from requirements.models import Approval

    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=version.project_id)
        locked = DesignVersion.objects.select_for_update().get(pk=version.pk)
        if project.status == Project.Status.ARCHIVED:
            raise DesignError("Archived projects cannot reject designs.", status=409)
        if locked.status != Status.DRAFT:
            raise DesignError("An approved design cannot be rejected.", status=409)
        Approval.objects.create(kind=locked.kind, design_version=locked, user=user,
                                decision=Approval.Decision.REJECTED, comment=comment.strip())
        record("design.rejected", user=user, project=project, design_id=locked.id, kind=locked.kind, number=locked.number)
        _decide_gate(locked, False, user, comment)
    return locked


def latest_decision(version: DesignVersion):
    return version.approvals.select_related("user").first()
