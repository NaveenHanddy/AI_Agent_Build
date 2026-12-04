from django.conf import settings
from django.db import models

from common.models import TimeStampedModel


class AuditLog(TimeStampedModel):
    """Who did what (docs/DATA_MODEL.md). Rows are only ever added: never changed or deleted.

    `details` holds ids, field names and statuses. Never put secrets, passwords, requirement
    text or model output in it.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, null=True, blank=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=50)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-id"]
        indexes = [models.Index(fields=["project", "-id"], name="audit_logs_project_idx")]

    def save(self, *args, **kwargs):
        if self.pk is not None and AuditLog.objects.filter(pk=self.pk).exists():
            raise ValueError("Audit log entries are never changed.")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.action} by {self.user_id or '-'} on project {self.project_id or '-'}"
