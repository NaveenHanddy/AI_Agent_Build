"""Approval subjects (task 27): what an owner approves, and what an approval gate waits on.

Each subject type is registered once here, with the model it lives in, the Approval column that
points at it, the approval kinds it takes and the key under which a workflow step reports it in
its output. Gates and the approvals list work through this registry only, so a later subject
(push requests in task 32, change sets in task 44, fix-limit decisions in task 45) is one
registration plus a migration that adds its Approval column, its kinds and the database check.
"""
from dataclasses import dataclass
from typing import Any, Callable, Optional

from django.apps import apps


@dataclass(frozen=True)
class SubjectType:
    name: str
    model: str  # "app_label.Model"
    output_key: str  # the key a producing step's output names it by
    is_approved: Callable[[Any], bool]
    label: Callable[[Any], Optional[int]]  # the number shown in lists (a version number), if any
    approval_field: str = ""  # the Approval column; blank for a subject with no Approval rows (tests)
    kinds: tuple[str, ...] = ()
    project_path: str = "project_id"  # from the subject to its project

    def get(self, subject_id: int):
        return apps.get_model(self.model).objects.filter(pk=subject_id).first()


_SUBJECTS: dict[str, SubjectType] = {}


def register_subject(subject: SubjectType) -> SubjectType:
    if subject.name in _SUBJECTS and _SUBJECTS[subject.name] != subject:
        raise ValueError(f"Subject type '{subject.name}' is already registered.")
    _SUBJECTS[subject.name] = subject
    return subject


def unregister_subject(name: str) -> None:
    """For tests that register a subject of their own."""
    _SUBJECTS.pop(name, None)


def get_subject(name: str) -> SubjectType:
    try:
        return _SUBJECTS[name]
    except KeyError:
        raise ValueError(f"Unknown approval subject '{name}'.") from None


def subject_types() -> list[SubjectType]:
    return list(_SUBJECTS.values())


def approval_subjects() -> list[SubjectType]:
    """The subject types that Approval rows can point at."""
    return [s for s in _SUBJECTS.values() if s.approval_field]


REQUIREMENT_VERSION = register_subject(SubjectType(
    name="requirement_version",
    model="requirements.RequirementVersion",
    output_key="version_id",
    is_approved=lambda v: v.status == "approved",
    label=lambda v: v.number,
    approval_field="requirement_version",
    kinds=("requirement",),
))

DESIGN_VERSION = register_subject(SubjectType(
    name="design_version",
    model="designs.DesignVersion",
    output_key="design_version_id",
    is_approved=lambda v: v.status == "approved",
    label=lambda v: v.number,
    approval_field="design_version",
    kinds=("architecture", "database"),
))
