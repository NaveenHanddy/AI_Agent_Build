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
    input_hash = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        help_text="sha256 of the assembled input, prompt version and model (context.services.input_hash).",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "agent_executions"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Execution {self.pk} ({self.status})"


class AgentEvalRun(TimeStampedModel):
    """One run of the evaluation set for an agent (AR-01, docs/TESTING.md). Not tied to a project:
    the cases are made-up texts in agents/evals/cases."""

    class Status(models.TextChoices):
        RUNNING = "running"
        FINISHED = "finished"
        FAILED = "failed"

    agent = models.CharField(max_length=50)
    prompt_version = models.CharField(max_length=50)
    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=100)
    started_by = models.CharField(
        max_length=150, blank=True, default="", help_text="Operating-system user who ran the command."
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RUNNING)
    cases_total = models.PositiveIntegerField(default=0)
    cases_passed = models.PositiveIntegerField(default=0)
    checks_total = models.PositiveIntegerField(default=0)
    checks_passed = models.PositiveIntegerField(default=0)
    results = models.JSONField(default=list, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "agent_eval_runs"
        ordering = ["-created_at", "-id"]

    @property
    def score(self) -> float:
        return self.checks_passed / self.checks_total if self.checks_total else 0.0

    def __str__(self) -> str:
        return f"Eval {self.pk} {self.agent} {self.prompt_version} {self.provider}/{self.model}"
