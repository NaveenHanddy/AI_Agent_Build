from django.contrib import admin

from requirements.models import ProjectRequirement, RequirementItem, RequirementVersion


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
