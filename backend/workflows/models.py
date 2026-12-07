from django.conf import settings
from django.db import models
from django.db.models import Q

from common.models import TimeStampedModel


class WorkflowRun(TimeStampedModel):
    """One run of a workflow template (docs/ARCHITECTURE.md, Orchestrator). Its tasks are
    AgentTask rows; workflows.tasks.advance is the only thing that moves it on."""

    class Template(models.TextChoices):
        DESIGN = "design"
        DESIGN_UPDATE = "design_update"

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        WAITING_APPROVAL = "waiting_approval"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        CANCELLED = "cancelled"

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="workflow_runs")
    template = models.CharField(max_length=30, choices=Template.choices)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.PENDING)
    input = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "workflow_runs"
        ordering = ["-created_at", "-id"]
        constraints = [
            # At most one pending, running or waiting workflow per project.
            models.UniqueConstraint(
                fields=["project"],
                condition=Q(status__in=["pending", "running", "waiting_approval"]),
                name="workflow_runs_one_active_per_project",
            ),
        ]

    def __str__(self) -> str:
        return f"Workflow {self.pk} {self.template} ({self.status})"


class AgentTask(TimeStampedModel):
    """One step of a workflow run: an agent run or an owner approval gate."""

    class Kind(models.TextChoices):
        AGENT = "agent"
        APPROVAL_GATE = "approval_gate"

    class Status(models.TextChoices):
        BLOCKED = "blocked"
        READY = "ready"
        RUNNING = "running"
        WAITING_APPROVAL = "waiting_approval"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        CANCELLED = "cancelled"

    workflow_run = models.ForeignKey(WorkflowRun, on_delete=models.CASCADE, related_name="tasks")
    key = models.CharField(max_length=50)
    position = models.PositiveIntegerField(default=0)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    agent = models.CharField(max_length=50, blank=True, default="", help_text="Registry name; blank for gates.")
    depends_on = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.BLOCKED)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=2)
    execution = models.ForeignKey(
        "agents.AgentExecution", on_delete=models.SET_NULL, null=True, blank=True, related_name="workflow_tasks",
        help_text="The latest agent run of this task.",
    )
    output = models.JSONField(default=dict, blank=True)
    subject = models.JSONField(
        default=dict, blank=True,
        help_text="Gates: {type} from the template; {type, id} once the gate waits (workflows.subjects).",
    )
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "agent_tasks"
        ordering = ["workflow_run", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["workflow_run", "key"], name="agent_tasks_unique_key"),
        ]

    def __str__(self) -> str:
        return f"Task {self.key} of workflow {self.workflow_run_id} ({self.status})"
