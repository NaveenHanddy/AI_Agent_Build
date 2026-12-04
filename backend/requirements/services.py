"""Requirement input and version creation. Callers check project access first
(projects.access); these functions enforce the data rules."""
import re
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from pydantic import ValidationError

from projects.models import Project
from requirements.models import ProjectRequirement, RequirementItem, RequirementVersion
from requirements.schemas import VersionData

CODE_PREFIXES = {
    RequirementItem.Type.FUNCTIONAL: "FR",
    RequirementItem.Type.NON_FUNCTIONAL: "NFR",
    RequirementItem.Type.BUSINESS_RULE: "BR",
    RequirementItem.Type.TECHNICAL: "TR",
}
CODE_PATTERN = re.compile(r"^(FR|NFR|BR|TR)-(\d+)$")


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
    return ProjectRequirement.objects.create(project=project, raw_text=raw_text, created_by=user)


def _validation_errors(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(part) for part in err['loc']) or '(root)'}: {err['msg']}" for err in exc.errors()
    ]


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
    Codes are never reused, even after an item is removed.
    """
    try:
        data = VersionData.model_validate(data.model_dump() if isinstance(data, VersionData) else data)
    except ValidationError as exc:
        raise RequirementError("The version data is invalid.", _validation_errors(exc)) from None
    if source_input.project_id != project.id:
        raise RequirementError("The requirement input belongs to another project.")
    if base_version is not None and base_version.project_id != project.id:
        raise RequirementError("The base version belongs to another project.")

    with transaction.atomic():
        # Lock the project so version numbers and new codes are allocated one writer at a time.
        Project.objects.select_for_update().get(pk=project.pk)

        assigned = set(
            RequirementItem.objects.filter(version__project=project).values_list("code", flat=True)
        )
        next_number = _next_numbers(assigned)

        errors, seen, codes = [], set(), []
        for index, item in enumerate(data.items):
            if item.code is None:
                if item.status == RequirementItem.Status.REMOVED:
                    errors.append(f"items.{index}: a new item cannot be marked removed")
                    codes.append(None)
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

        number = (
            RequirementVersion.objects.filter(project=project).aggregate(n=Max("number"))["n"] or 0
        ) + 1
        version = RequirementVersion.objects.create(
            project=project,
            number=number,
            source_input=source_input,
            content=data.content.model_dump(),
            created_by=created_by,
        )
        RequirementItem.objects.bulk_create(
            RequirementItem(
                version=version,
                position=position,
                code=code,
                **item.model_dump(exclude={"code"}),
            )
            for position, (code, item) in enumerate(zip(codes, data.items), start=1)
        )
    return version


def _next_numbers(assigned: set[str]) -> dict[str, int]:
    highest = {prefix: 0 for prefix in CODE_PREFIXES.values()}
    for code in assigned:
        match = CODE_PATTERN.match(code)
        if match:
            prefix, number = match.group(1), int(match.group(2))
            highest[prefix] = max(highest[prefix], number)
    return {prefix: n + 1 for prefix, n in highest.items()}
