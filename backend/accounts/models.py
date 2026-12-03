from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower

from common.models import TimeStampedModel


class User(AbstractUser, TimeStampedModel):
    """Platform user. Signs in with either username or email (accounts.backends)."""

    email = models.EmailField("email address", unique=True)

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(Lower("username"), name="users_username_ci_unique"),
            models.UniqueConstraint(Lower("email"), name="users_email_ci_unique"),
        ]
