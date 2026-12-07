from django.contrib import admin

from requirements.models import Approval, ProjectRequirement, RequirementItem, RequirementVersion, SrsDocument


class RequirementItemInline(admin.TabularInline):
    model = RequirementItem
    extra = 0


@admin.register(RequirementVersion)
class RequirementVersionAdmin(admin.ModelAdmin):
    list_display = ("project", "number", "status", "created_by", "created_at")
    list_filter = ("status",)
    inlines = [RequirementItemInline]


@admin.register(ProjectRequirement)
class ProjectRequirementAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "created_by", "created_at")
    readonly_fields = ("project", "raw_text", "created_by")


@admin.register(Approval)
class ApprovalAdmin(admin.ModelAdmin):
    list_display = ("kind", "requirement_version", "user", "decision", "created_at")


@admin.register(SrsDocument)
class SrsDocumentAdmin(admin.ModelAdmin):
    list_display = ("version", "created_at")
    readonly_fields = ("version", "markdown")
