"""Create or activate the model configuration for a purpose. Safe to run more than once."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS, PURPOSES, AIModelConfig


class Command(BaseCommand):
    help = "Configure the active model for a purpose (default: requirement_analysis from OPENAI_MODEL)."

    def add_arguments(self, parser):
        parser.add_argument("--purpose", default=PURPOSE_REQUIREMENT_ANALYSIS, choices=PURPOSES)
        parser.add_argument("--provider", default="openai")
        parser.add_argument("--model", default=None, help="Defaults to the OPENAI_MODEL setting.")

    def handle(self, *args, purpose, provider, model, **options):
        model = (model if model is not None else settings.OPENAI_MODEL).strip()
        provider = provider.strip()
        if not model:
            raise CommandError("No model name given. Set OPENAI_MODEL in .env or pass --model.")
        if not provider:
            raise CommandError("--provider must not be empty.")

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
