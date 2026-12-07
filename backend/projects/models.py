from django.conf import settings
from django.db import models
from django.db.models import Q

from common.models import TimeStampedModel

MAX_CHANGE_FILES = 1000
MAX_CHANGE_LINES = 100_000


class Project(TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        ARCHIVED = "archived"

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_projects"
    )
    class Mode(models.TextChoices):
        # `build_new` (new projects from approved designs) comes after Stage 3.
        TEST_EXISTING = "test_existing"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.TEST_EXISTING)
    # A change above either threshold is "major" and needs the owner's approval (AR-27, task 44).
    major_change_files = models.PositiveIntegerField(default=10)
    major_change_lines = models.PositiveIntegerField(default=300)

    class Meta:
        db_table = "projects"
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(major_change_files__gte=1, major_change_files__lte=MAX_CHANGE_FILES),
                name="projects_major_change_files_range",
            ),
            models.CheckConstraint(
                condition=Q(major_change_lines__gte=1, major_change_lines__lte=MAX_CHANGE_LINES),
                name="projects_major_change_lines_range",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ProjectMember(TimeStampedModel):
    class Role(models.TextChoices):
        OWNER = "owner"
        EDITOR = "editor"
        VIEWER = "viewer"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_memberships"
    )
    role = models.CharField(max_length=20, choices=Role.choices)

    class Meta:
        db_table = "project_members"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["project", "user"], name="project_members_unique_user"),
        ]

    def __str__(self) -> str:
        return f"{self.user} ({self.role}) in {self.project}"
