from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


class AgentExecution(TimeStampedModel):
    """One agent run (docs/DATA_MODEL.md). `agent` names the runner in agents.registry."""

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        CANCELLED = "cancelled"
        INTERRUPTED = "interrupted"

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="agent_executions"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Who started the run. The draft version it saves is credited to them.",
    )
    agent = models.CharField(
        max_length=50,
        default="requirement_analysis",
        help_text="Which agent this run is for; see agents.registry.",
    )
    input = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    step = models.CharField(max_length=100, blank=True, default="")
    state = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    prompt_version = models.CharField(max_length=50, blank=True, default="")
    model = models.CharField(max_length=100, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "agent_executions"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Execution {self.pk} ({self.status})"
