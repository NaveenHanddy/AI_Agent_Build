from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


class DesignVersion(TimeStampedModel):
    """A numbered architecture or database design of a project (tasks 20 and 21). Same lifecycle
    as requirement versions: an approved one is read-only and editing it makes a new draft.
    `content` is validated by the kind's schema and code checks before every save."""

    class Kind(models.TextChoices):
        ARCHITECTURE = "architecture"
        DATABASE = "database"

    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="design_versions")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    based_on = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="derived_versions",
        help_text="The design (same kind) an edit or a change request started from.",
    )
    requirement_version = models.ForeignKey(
        "requirements.RequirementVersion", on_delete=models.PROTECT, related_name="design_versions",
        help_text="The approved requirement version it was made from.",
    )
    architecture_version = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="database_designs",
        help_text="For a database design: the approved architecture it used.",
    )
    content = models.JSONField(default=dict)
    stale_sections = models.JSONField(
        default=list, blank=True, help_text="[{section, reason, requirement_codes}] (task 22)."
    )
    execution = models.ForeignKey(
        "agents.AgentExecution", on_delete=models.SET_NULL, null=True, blank=True, related_name="design_versions",
        help_text="The agent run that produced it; empty for an edit.",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "design_versions"
        ordering = ["kind", "-number"]
        constraints = [
            models.UniqueConstraint(fields=["project", "kind", "number"], name="design_versions_unique_number"),
        ]

    def __str__(self) -> str:
        return f"Project {self.project_id} {self.kind} v{self.number} ({self.status})"
