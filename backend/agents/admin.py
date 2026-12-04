from django.contrib import admin

from agents.models import AgentExecution


@admin.register(AgentExecution)
class AgentExecutionAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "status", "step", "model", "created_at")
    list_filter = ("status",)
