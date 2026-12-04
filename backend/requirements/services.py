"""Requirement input, versions, edits and approval. Callers check project access first
(projects.access); these functions enforce the data rules (docs/DATA_MODEL.md)."""
import re
from datetime import datetime
from typing import Optional

from django.conf import settings
from django.db import transaction

from audit.services import record
from django.db.models import Max
from pydantic import ValidationError

from projects.models import Project
from requirements.models import (
    Approval,
    ProjectRequirement,
    RequirementItem,
    RequirementVersion,
    SrsDocument,
)
from requirements.schemas import ItemData, VersionData

CODE_PREFIXES = {
    RequirementItem.Type.FUNCTIONAL: "FR",
    RequirementItem.Type.NON_FUNCTIONAL: "NFR",
    RequirementItem.Type.BUSINESS_RULE: "BR",
    RequirementItem.Type.TECHNICAL: "TR",
}
CODE_PATTERN = re.compile(r"^(FR|NFR|BR|TR)-(\d+)$")
# Fields compared for the change summary.
ITEM_FIELDS = (
    "type", "module", "title", "description", "priority", "source", "status", "acceptance_criteria",
    "metric", "target", "unit",
)


class RequirementError(Exception):
    """A data rule was broken. `errors` lists readable problems."""

    def __init__(self, message: str, errors: Optional[list[str]] = None, status: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or [message]
        self.status = status


def submit_requirement(project: Project, user, raw_text: str) -> ProjectRequirement:
    if project.status == Project.Status.ARCHIVED:
        raise RequirementError("Archived projects cannot receive new requirements.", status=409)
    if not raw_text.strip():
        raise RequirementError("Requirement text must not be empty.")
    limit = settings.REQUIREMENT_MAX_CHARS
    if len(raw_text) > limit:
        raise RequirementError(f"Requirement text is longer than {limit} characters.")
    with transaction.atomic():
        requirement = ProjectRequirement.objects.create(project=project, raw_text=raw_text, created_by=user)
        record(
            "requirement.submitted", user=user, project=project,
            requirement_id=requirement.id, characters=len(raw_text),
        )
    return requirement


# --- Shared helpers -------------------------------------------------------------------


def _validation_errors(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(part) for part in err['loc']) or '(root)'}: {err['msg']}" for err in exc.errors()
    ]


def _validate(data) -> VersionData:
    try:
        return VersionData.model_validate(data.model_dump() if isinstance(data, VersionData) else data)
    except ValidationError as exc:
        raise RequirementError("The version data is invalid.", _validation_errors(exc)) from None


def _next_numbers(assigned: set[str]) -> dict[str, int]:
    highest = {prefix: 0 for prefix in CODE_PREFIXES.values()}
    for code in assigned:
        match = CODE_PATTERN.match(code)
        if match:
            prefix, number = match.group(1), int(match.group(2))
            highest[prefix] = max(highest[prefix], number)
    return {prefix: n + 1 for prefix, n in highest.items()}


def _assign_codes(project: Project, items: list[ItemData]) -> list[str]:
    """Codes for `items`: kept if given (must already exist in the project), otherwise the
    next unused code for the type. Call with the project row locked."""
    assigned = set(RequirementItem.objects.filter(version__project=project).values_list("code", flat=True))
    next_number = _next_numbers(assigned)
    errors, seen, codes = [], set(), []
    for index, item in enumerate(items):
        if item.code is None:
            if item.status == RequirementItem.Status.REMOVED:
                errors.append(f"items.{index}: a new item cannot be marked removed")
                codes.append("")
                continue
            prefix = CODE_PREFIXES[item.type]
            code = f"{prefix}-{next_number[prefix]:03d}"
            next_number[prefix] += 1
        else:
            code = item.code.strip().upper()
            if code not in assigned:
                errors.append(f"items.{index}.code: '{item.code}' has not been assigned in this project")
        if code in seen:
            errors.append(f"items.{index}.code: '{code}' appears more than once")
        seen.add(code)
        codes.append(code)
    if errors:
        raise RequirementError("The version data is invalid.", errors)
    return codes


def _omitted_as_removed(previous: list[RequirementItem], kept_codes: set[str], only_active: bool) -> list[ItemData]:
    """Items of an earlier set that an edit left out, kept with status `removed` so the
    change stays visible and the code can never be handed out again."""
    omitted = []
    for item in previous:
        if item.code in kept_codes or (only_active and item.status != RequirementItem.Status.ACTIVE):
            continue
        data = {field: getattr(item, field) for field in ITEM_FIELDS}
        omitted.append(ItemData(**{**data, "code": item.code, "status": RequirementItem.Status.REMOVED}))
    return omitted


def _write_items(version: RequirementVersion, items: list[ItemData], codes: list[str]) -> None:
    RequirementItem.objects.bulk_create(
        RequirementItem(version=version, position=position, code=code, **item.model_dump(exclude={"code"}))
        for position, (code, item) in enumerate(zip(codes, items), start=1)
    )


# --- Creating and editing versions ------------------------------------------------------


def create_version(
    *,
    project: Project,
    source_input: ProjectRequirement,
    data: dict | VersionData,
    created_by,
    base_version: Optional[RequirementVersion] = None,
) -> RequirementVersion:
    """Validate `data` ({"content": ..., "items": [...]}) and save it as the project's next draft.

    Items with a `code` keep it: the code must already have been assigned in this project.
    Items without one get the next unused code for their type (FR-, NFR-, BR-, TR-).
    Codes are never reused, even after an item is removed. Active items of `base_version`
    that `data` leaves out are kept as `removed`.
    """
    data = _validate(data)
    if source_input.project_id != project.id:
        raise RequirementError("The requirement input belongs to another project.")
    if base_version is not None and base_version.project_id != project.id:
        raise RequirementError("The base version belongs to another project.")

    with transaction.atomic():
        # Lock the project so version numbers and new codes are allocated one writer at a time.
        Project.objects.select_for_update().get(pk=project.pk)
        items = list(data.items)
        codes = _assign_codes(project, items)
        if base_version is not None:
            omitted = _omitted_as_removed(list(base_version.items.all()), set(codes), only_active=True)
            items += omitted
            codes += [item.code for item in omitted]

        number = (RequirementVersion.objects.filter(project=project).aggregate(n=Max("number"))["n"] or 0) + 1
        version = RequirementVersion.objects.create(
            project=project,
            number=number,
            source_input=source_input,
            based_on=base_version,
            content=data.content.model_dump(),
            created_by=created_by,
        )
        _write_items(version, items, codes)
    return version


def _to_ms(value: datetime) -> datetime:
    """The API sends timestamps to the millisecond; the database keeps microseconds."""
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def edit_version(
    version: RequirementVersion,
    data: dict,
    user,
    expected_updated_at: Optional[datetime] = None,
) -> tuple[RequirementVersion, bool]:
    """Edit a version. A draft is changed in place; an approved version stays as it is and the
    edit becomes a new draft based on it. Returns (version, created_new_draft)."""
    data = _validate(data)
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=version.project_id)
        locked = RequirementVersion.objects.select_for_update().get(pk=version.pk)
        if project.status == Project.Status.ARCHIVED:
            raise RequirementError("Archived projects cannot be edited.", status=409)
        if expected_updated_at is not None and _to_ms(locked.updated_at) != _to_ms(expected_updated_at):
            raise RequirementError(
                "This version was changed by someone else. Reload it and try again.", status=409
            )

        if locked.status == RequirementVersion.Status.APPROVED:
            new_draft = create_version(
                project=project,
                source_input=locked.source_input,
                data=data,
                created_by=user,
                base_version=locked,
            )
            record(
                "version.draft_created", user=user, project=project,
                version_id=new_draft.id, number=new_draft.number, based_on_number=locked.number,
            )
            return new_draft, True

        items = list(data.items)
        codes = _assign_codes(project, items)
        previous = list(locked.items.all())
        omitted = _omitted_as_removed(previous, set(codes), only_active=False)
        items += omitted
        codes += [item.code for item in omitted]
        locked.items.all().delete()
        _write_items(locked, items, codes)
        locked.content = data.content.model_dump()
        locked.save(update_fields=["content", "updated_at"])
        record("version.edited", user=user, project=project, version_id=locked.id, number=locked.number)
    return locked, False


# --- Approval ---------------------------------------------------------------------------


def approve_version(version: RequirementVersion, user, comment: str = "") -> RequirementVersion:
    """Approve a draft: record the approval and freeze its SRS markdown, in one transaction."""
    from requirements.srs import build_srs

    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=version.project_id)
        locked = RequirementVersion.objects.select_for_update().get(pk=version.pk)
        if project.status == Project.Status.ARCHIVED:
            raise RequirementError("Archived projects cannot approve versions.", status=409)
        if locked.status != RequirementVersion.Status.DRAFT:
            raise RequirementError("This version is already approved.", status=409)
        if not locked.items.filter(status=RequirementItem.Status.ACTIVE).exists():
            raise RequirementError("A version with no active requirements cannot be approved.")
        missing = missing_targets(locked)
        if missing:
            raise RequirementError(
                f"These non-functional requirements need a measurable target: {', '.join(missing)}."
            )
        locked.status = RequirementVersion.Status.APPROVED
        locked.save(update_fields=["status", "updated_at"])
        Approval.objects.create(
            version=locked, user=user, decision=Approval.Decision.APPROVED, comment=comment.strip()
        )
        SrsDocument.objects.create(version=locked, markdown=build_srs(locked))
        record("version.approved", user=user, project=project, version_id=locked.id, number=locked.number)
    return locked


def missing_targets(version: RequirementVersion) -> list[str]:
    """Codes of active non-functional items without a metric and target (AR-10)."""
    return [
        item.code
        for item in version.items.filter(
            status=RequirementItem.Status.ACTIVE, type=RequirementItem.Type.NON_FUNCTIONAL
        )
        if not (item.metric and item.target)
    ]


def latest_approval(version: RequirementVersion) -> Optional[Approval]:
    return (
        version.approvals.select_related("user").filter(decision=Approval.Decision.APPROVED).first()
    )


# --- History ----------------------------------------------------------------------------


def change_summary(version: RequirementVersion) -> Optional[dict]:
    """Codes added, removed and changed compared with the version it was based on."""
    if version.based_on_id is None:
        return None

    def active(v):
        return {
            i.code: {f: getattr(i, f) for f in ITEM_FIELDS}
            for i in v.items.filter(status=RequirementItem.Status.ACTIVE)
        }

    before, after = active(version.based_on), active(version)
    return {
        "based_on_number": version.based_on.number,
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(code for code in set(before) & set(after) if before[code] != after[code]),
    }
