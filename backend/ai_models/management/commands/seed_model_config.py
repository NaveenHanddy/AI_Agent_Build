"""Create or activate the model configuration for a purpose. Safe to run more than once."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS, PURPOSES, AIModelConfig


class Command(BaseCommand):
    help = "Configure the active model for a purpose (defaults: AI_PROVIDER and AI_MODEL, or OPENAI_MODEL)."

    def add_arguments(self, parser):
        parser.add_argument("--purpose", default=PURPOSE_REQUIREMENT_ANALYSIS, choices=PURPOSES)
        parser.add_argument("--provider", default=None, help="Defaults to AI_PROVIDER (openai).")
        parser.add_argument("--model", default=None, help="Defaults to AI_MODEL, or OPENAI_MODEL for openai.")

    def handle(self, *args, purpose, provider, model, **options):
        provider = (provider if provider is not None else settings.AI_PROVIDER).strip().lower()
        if not provider:
            raise CommandError("--provider must not be empty.")
        if provider not in settings.MODEL_PROVIDERS:
            known = ", ".join(sorted(settings.MODEL_PROVIDERS))
            raise CommandError(f"Unknown provider '{provider}'. Known providers: {known} (docs/SETUP.md).")
        if model is None:
            model = settings.AI_MODEL or (settings.OPENAI_MODEL if provider == "openai" else "")
        model = model.strip()
        if not model:
            raise CommandError("No model name given. Set AI_MODEL (or OPENAI_MODEL for openai) in .env, or pass --model.")

        with transaction.atomic():
            current = AIModelConfig.objects.select_for_update().filter(purpose=purpose, active=True).first()
            if current and (current.provider, current.model) == (provider, model):
                self.stdout.write(f"Already configured: {current}")
                return
            AIModelConfig.objects.filter(purpose=purpose, active=True).update(active=False)
            config = (
                AIModelConfig.objects.filter(purpose=purpose, provider=provider, model=model)
                .order_by("id")
                .first()
            )
            if config is None:
                config = AIModelConfig.objects.create(purpose=purpose, provider=provider, model=model)
            else:
                config.active = True
                config.save(update_fields=["active", "updated_at"])
        self.stdout.write(self.style.SUCCESS(f"Configured: {config}"))
