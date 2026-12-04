from django.contrib import admin

from agents.models import AgentEvalRun, AgentExecution


@admin.register(AgentExecution)
class AgentExecutionAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "agent", "status", "step", "model", "created_at")
    list_filter = ("status", "agent")


@admin.register(AgentEvalRun)
class AgentEvalRunAdmin(admin.ModelAdmin):
    """Read-only: eval runs are written only by `manage.py run_agent_evals`."""

    list_display = ("id", "agent", "prompt_version", "model", "status", "cases_passed", "cases_total", "score_display", "created_at")
    list_filter = ("agent", "prompt_version", "status")

    @admin.display(description="score")
    def score_display(self, obj):
        return f"{obj.score:.0%}"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]
