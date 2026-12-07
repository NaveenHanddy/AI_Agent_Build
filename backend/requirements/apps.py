from django.apps import AppConfig


class RequirementsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "requirements"

    def ready(self):
        from django.db import transaction
        from django.db.models.signals import post_delete

        from requirements.models import RequirementFile

        def remove_file(sender, instance, **kwargs):
            # Uploads are deleted only with their project (docs/DATA_MODEL.md); the stored file
            # goes once the delete is committed.
            from requirements.services import remove_stored_file

            transaction.on_commit(lambda: remove_stored_file(instance.storage_path))

        post_delete.connect(remove_file, sender=RequirementFile, dispatch_uid="requirement_file_remove")
