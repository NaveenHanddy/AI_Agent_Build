"""Django settings. Every deployment-specific value comes from the environment.

Locally, values are loaded from the repository's `.env` file (see `.env.example`).
Set DJANGO_ENV_FILE to load a different file instead.
"""
import os
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent

env = environ.Env()
_env_file = Path(os.environ.get("DJANGO_ENV_FILE", REPO_DIR / ".env"))
if _env_file.is_file():
    environ.Env.read_env(_env_file)

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY.strip():
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must not be empty.")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "projects",
    "agents",
    "ai_models",
    "requirements",
    "audit",
]

MIDDLEWARE = [
    "config.middleware.ApiErrorShapeMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.UsernameOrEmailBackend"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# `manage.py collectstatic` copies the admin's files here for the web server (docs/SETUP.md).
STATIC_ROOT = env("DJANGO_STATIC_ROOT", default=str(REPO_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Model interface (backend/ai_models). Model names come from the ai_model_config table;
# OPENAI_MODEL is only the default for `manage.py seed_model_config`.
OPENAI_MODEL = env("OPENAI_MODEL", default="")
OPENAI_API_KEY = env("OPENAI_API_KEY", default="")  # Secret: never log it.
AI_MODEL_TIMEOUT_SECONDS = env.int("AI_MODEL_TIMEOUT_SECONDS", default=60)
if AI_MODEL_TIMEOUT_SECONDS <= 0:
    raise ImproperlyConfigured("AI_MODEL_TIMEOUT_SECONDS must be positive.")
AI_MODEL_MAX_RETRIES = env.int("AI_MODEL_MAX_RETRIES", default=3)
if AI_MODEL_MAX_RETRIES < 0:
    raise ImproperlyConfigured("AI_MODEL_MAX_RETRIES must not be negative.")

# Most tokens one agent run may use before it is stopped (docs/SECURITY.md, AR-06).
AGENT_MAX_TOKENS_PER_RUN = env.int("AGENT_MAX_TOKENS_PER_RUN", default=100000)
if AGENT_MAX_TOKENS_PER_RUN <= 0:
    raise ImproperlyConfigured("AGENT_MAX_TOKENS_PER_RUN must be positive.")

# LangSmith (installed with LangGraph) uploads run data, including requirement text, when
# tracing is enabled. It is forced off whatever the environment says.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"

# Celery (docs/ARCHITECTURE.md). Run status lives in agent_executions, so results are not stored.
# Tasks are acknowledged on receipt: a crashed worker's run is marked interrupted (agents.services)
# rather than redelivered, so a model call is never silently repeated.
CELERY_BROKER_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = False
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)

# Longest an agent run may take (docs/SECURITY.md, AR-06). Celery kills it 30 s later.
AGENT_RUN_TIME_LIMIT_SECONDS = env.int("AGENT_RUN_TIME_LIMIT_SECONDS", default=600)
if AGENT_RUN_TIME_LIMIT_SECONDS <= 0:
    raise ImproperlyConfigured("AGENT_RUN_TIME_LIMIT_SECONDS must be positive.")

# Largest requirement text accepted, in characters (docs/SECURITY.md: limit input size).
REQUIREMENT_MAX_CHARS = env.int("REQUIREMENT_MAX_CHARS", default=50000)
if REQUIREMENT_MAX_CHARS <= 0:
    raise ImproperlyConfigured("REQUIREMENT_MAX_CHARS must be positive.")

# Session authentication with CSRF protection (docs/ARCHITECTURE.md).
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

# Logs go to stderr (the terminal, or the systemd journal in production), whatever DEBUG is.
# Django's defaults print nothing when DEBUG is off. Never log secrets or requirement text.
LOG_LEVEL = env("DJANGO_LOG_LEVEL", default="WARNING").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}

# Production behind an HTTPS reverse proxy (docs/SETUP.md). All off by default.
# Origins allowed to send unsafe requests, e.g. https://ai.example.com.
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])
# Trust the proxy's X-Forwarded-Proto header. Enable only when the proxy always sets it.
if env.bool("DJANGO_BEHIND_HTTPS_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=0)
if SECURE_HSTS_SECONDS < 0:
    raise ImproperlyConfigured("DJANGO_SECURE_HSTS_SECONDS must not be negative.")
