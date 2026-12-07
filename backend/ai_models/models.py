from django.db import models
from django.db.models import Q

from common.models import TimeStampedModel

# Purposes the platform asks models for. Each needs one active ai_model_config row.
PURPOSE_REQUIREMENT_ANALYSIS = "requirement_analysis"
PURPOSE_ARCHITECTURE_DESIGN = "architecture_design"
PURPOSE_DATABASE_DESIGN = "database_design"
PURPOSES = [PURPOSE_REQUIREMENT_ANALYSIS, PURPOSE_ARCHITECTURE_DESIGN, PURPOSE_DATABASE_DESIGN]


class AIModelConfig(TimeStampedModel):
    """Which provider and model serve a purpose. Model names live here, never in code."""

    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=100)
    purpose = models.CharField(max_length=50)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "ai_model_config"
        ordering = ["purpose", "-active", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["purpose"], condition=Q(active=True), name="ai_model_config_one_active_per_purpose"
            ),
        ]

    def __str__(self) -> str:
        state = "active" if self.active else "inactive"
        return f"{self.purpose}: {self.provider}/{self.model} ({state})"


class AIModelUsage(TimeStampedModel):
    """One row per model call, successful or not (docs/TESTING.md: usage recorded for every call)."""

    class Status(models.TextChoices):
        SUCCESS = "success"
        ERROR = "error"

    execution = models.ForeignKey(
        "agents.AgentExecution", on_delete=models.CASCADE, related_name="model_usage", null=True, blank=True
    )
    eval_run = models.ForeignKey(
        "agents.AgentEvalRun", on_delete=models.CASCADE, related_name="model_usage", null=True, blank=True
    )
    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=100)
    purpose = models.CharField(max_length=50)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices)
    error_code = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        db_table = "ai_model_usage"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(execution__isnull=False, eval_run__isnull=True)
                | Q(execution__isnull=True, eval_run__isnull=False),
                name="ai_model_usage_execution_xor_eval_run",
            )
        ]

    def __str__(self) -> str:
        return f"{self.model} {self.status} ({self.input_tokens}+{self.output_tokens} tokens)"
