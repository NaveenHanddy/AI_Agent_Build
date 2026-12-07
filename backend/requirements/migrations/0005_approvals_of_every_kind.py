"""Approvals of every kind (task 19): `version` becomes `requirement_version` (rows are kept)
and existing rows become kind `requirement`."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("requirements", "0004_requirement_files"),
    ]

    operations = [
        migrations.RenameField(model_name="approval", old_name="version", new_name="requirement_version"),
        migrations.AlterField(
            model_name="approval",
            name="requirement_version",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="approvals",
                to="requirements.requirementversion",
            ),
        ),
        migrations.AddField(
            model_name="approval",
            name="kind",
            field=models.CharField(
                choices=[("requirement", "Requirement"), ("architecture", "Architecture"), ("database", "Database")],
                default="requirement",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="approval",
            name="decision",
            field=models.CharField(choices=[("approved", "Approved"), ("rejected", "Rejected")], max_length=20),
        ),
        migrations.AddConstraint(
            model_name="approval",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind", "requirement"), ("requirement_version__isnull", False)),
                name="approvals_subject_matches_kind",
            ),
        ),
    ]
