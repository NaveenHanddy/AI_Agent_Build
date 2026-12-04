from django.contrib import admin

from ai_models.models import AIModelConfig, AIModelUsage


@admin.register(AIModelConfig)
class AIModelConfigAdmin(admin.ModelAdmin):
    list_display = ("purpose", "provider", "model", "active", "updated_at")
    list_filter = ("purpose", "provider", "active")


@admin.register(AIModelUsage)
class AIModelUsageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "execution", "eval_run", "model", "status", "input_tokens", "output_tokens", "duration_ms")
    list_filter = ("status", "provider", "model")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
