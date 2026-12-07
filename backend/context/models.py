from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


class ContextEntry(TimeStampedModel):
    """Project context (FR-019): what agents should know about a project besides its current
    input. Written automatically when a version is approved, and by editors (standards,
    technology). Always read through a project filter: context never crosses projects."""

    class Kind(models.TextChoices):
        REQUIREMENTS = "requirements"  # Summary of an approved requirement version (automatic).
        ARCHITECTURE_DECISION = "architecture_decision"  # From an approved architecture (automatic).
        STANDARD = "standard"  # Written by people: coding, naming, security standards.
        TECHNOLOGY = "technology"  # Written by people: fixed technology choices.

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="context_entries")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    title = models.CharField(max_length=200)
    content = models.TextField()
    source_requirement_version = models.ForeignKey(
        "requirements.RequirementVersion",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="context_entries",
        help_text="The approved version this entry was written from; empty for entries people write.",
    )
    source_design_version = models.ForeignKey(
        "designs.DesignVersion",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="context_entries",
        help_text="The approved design this entry was written from (architecture decisions).",
    )
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "project_context"
        ordering = ["-active", "kind", "-created_at", "-id"]
        indexes = [models.Index(fields=["project", "active"], name="project_context_active")]

    def __str__(self) -> str:
        return f"{self.kind}: {self.title} (project {self.project_id})"
