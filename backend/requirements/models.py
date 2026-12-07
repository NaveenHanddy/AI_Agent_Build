from django.conf import settings
from django.db import models
from django.db.models import Q

from common.models import TimeStampedModel


class ProjectRequirement(TimeStampedModel):
    """Raw requirement text exactly as submitted. Never edited (docs/DATA_MODEL.md)."""

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="requirements"
    )
    raw_text = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "project_requirements"
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None and ProjectRequirement.objects.filter(pk=self.pk).exists():
            raise ValueError("Submitted requirement text is never edited.")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"Requirement input {self.pk} for project {self.project_id}"


class RequirementVersion(TimeStampedModel):
    """A numbered set of requirements for a project. Approved versions are read-only."""

    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="requirement_versions"
    )
    number = models.PositiveIntegerField()
    source_input = models.ForeignKey(
        ProjectRequirement, on_delete=models.PROTECT, related_name="versions"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    based_on = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derived_versions",
        help_text="The version an edit started from. Empty for a version made by an analysis.",
    )
    # Everything the analysis produced except the requirements themselves, which are
    # stored as RequirementItem rows: overview, modules, dependencies, assumptions,
    # clarification_questions (requirements.schemas.VersionContent).
    content = models.JSONField(default=dict)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "requirement_versions"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["project", "number"], name="requirement_versions_unique_number"),
        ]

    def __str__(self) -> str:
        return f"Project {self.project_id} v{self.number} ({self.status})"


class RequirementItem(TimeStampedModel):
    class Type(models.TextChoices):
        FUNCTIONAL = "functional"
        NON_FUNCTIONAL = "non_functional"
        BUSINESS_RULE = "business_rule"
        TECHNICAL = "technical"

    class Priority(models.TextChoices):
        MUST = "must"
        SHOULD = "should"
        COULD = "could"

    class Source(models.TextChoices):
        STATED = "stated"
        INFERRED = "inferred"

    class Status(models.TextChoices):
        ACTIVE = "active"
        REMOVED = "removed"  # Dropped in this version; kept so the change and its code stay visible.

    version = models.ForeignKey(RequirementVersion, on_delete=models.CASCADE, related_name="items")
    position = models.PositiveIntegerField()
    code = models.CharField(max_length=20)
    type = models.CharField(max_length=20, choices=Type.choices)
    module = models.CharField(max_length=200, blank=True, default="")
    title = models.CharField(max_length=300)
    description = models.TextField()
    priority = models.CharField(max_length=10, choices=Priority.choices)
    source = models.CharField(max_length=10, choices=Source.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    acceptance_criteria = models.JSONField(default=list)
    # Measurable target of a non-functional requirement (AR-10), e.g. "p95 page load time", "2",
    # "seconds". Blank for other types, and for older NFRs that still need a target.
    metric = models.CharField(max_length=200, blank=True, default="")
    target = models.CharField(max_length=100, blank=True, default="")
    unit = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        db_table = "requirement_items"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="requirement_items_unique_code"),
            models.UniqueConstraint(fields=["version", "position"], name="requirement_items_unique_position"),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.title}"


class Approval(TimeStampedModel):
    """An owner's decision, of every kind (FR-024, task 19). Exactly one subject is set, and it
    matches `kind` (database check). Subject types are registered in workflows.subjects (task 27);
    each new one adds its column, its kinds and its part of the check."""

    class Kind(models.TextChoices):
        REQUIREMENT = "requirement"
        ARCHITECTURE = "architecture"
        DATABASE = "database"

    class Decision(models.TextChoices):
        APPROVED = "approved"
        REJECTED = "rejected"

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.REQUIREMENT)
    requirement_version = models.ForeignKey(
        RequirementVersion, on_delete=models.CASCADE, null=True, blank=True, related_name="approvals"
    )
    design_version = models.ForeignKey(
        "designs.DesignVersion", on_delete=models.CASCADE, null=True, blank=True, related_name="approvals"
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=Decision.choices)
    comment = models.TextField(blank=True, default="")

    class Meta:
        db_table = "approvals"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind="requirement", requirement_version__isnull=False, design_version__isnull=True)
                | Q(kind__in=["architecture", "database"], requirement_version__isnull=True, design_version__isnull=False),
                name="approvals_subject_matches_kind",
            ),
        ]

    @property
    def subject_type(self):
        """The registered subject type of this approval (workflows.subjects)."""
        from workflows.subjects import approval_subjects

        for subject_type in approval_subjects():
            if getattr(self, f"{subject_type.approval_field}_id") is not None:
                return subject_type
        return None

    @property
    def subject(self):
        subject_type = self.subject_type
        return getattr(self, subject_type.approval_field) if subject_type else None

    def __str__(self) -> str:
        subject_type = self.subject_type
        label = subject_type.label(self.subject) if subject_type else None
        return f"{self.decision} {self.kind}{f' v{label}' if label is not None else ''} by {self.user}"


class SrsDocument(TimeStampedModel):
    """The SRS markdown frozen when a version is approved. Drafts are rendered on request."""

    version = models.OneToOneField(RequirementVersion, on_delete=models.CASCADE, related_name="srs_document")
    markdown = models.TextField()

    class Meta:
        db_table = "srs_documents"

    def __str__(self) -> str:
        return f"SRS for {self.version}"


class RequirementFile(TimeStampedModel):
    """An uploaded requirement document (task 16). Only files whose text was extracted are kept;
    the text is saved as a ProjectRequirement. The file is untrusted data (docs/SECURITY.md)."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="requirement_files")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    original_name = models.CharField(max_length=255)  # Display only; never used as a path.
    content_type = models.CharField(max_length=100)  # Detected from the bytes.
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    storage_path = models.CharField(max_length=100, unique=True)  # <project_id>/<uuid>, under MEDIA_ROOT
    characters = models.PositiveIntegerField()
    extracted_input = models.OneToOneField(ProjectRequirement, on_delete=models.CASCADE, related_name="file")

    class Meta:
        db_table = "requirement_files"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"File {self.pk} ({self.original_name}) for project {self.project_id}"
