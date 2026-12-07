"""Django settings. Every deployment-specific value comes from the environment.

Locally, values are loaded from the repository's `.env` file (see `.env.example`).
Set DJANGO_ENV_FILE to load a different file instead.
"""
import os
import re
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
    "context",
    "workflows",
    "designs",
]

MIDDLEWARE = [
    "config.middleware.ApiErrorShapeMiddleware",
    "config.middleware.UploadSizeMiddleware",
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
# Defaults for `manage.py seed_model_config` (docs/SETUP.md). AI_MODEL falls back to OPENAI_MODEL
# when the provider is openai.
AI_PROVIDER = env("AI_PROVIDER", default="openai").strip().lower()
AI_MODEL = env("AI_MODEL", default="").strip()

# Model providers (docs/ARCHITECTURE.md, Model interface). API keys come only from the
# environment and are never logged or stored. `json_mode` for OpenAI-compatible platforms:
# json_schema (ask the platform to follow the schema) or json_object (plain JSON; the schema
# goes in the prompt), for models that reject schemas.
_JSON_MODES = ("json_schema", "json_object")
_PROVIDER_NAME = re.compile(r"^[a-z][a-z0-9_]{0,29}$")


def _json_mode(name: str, default: str) -> str:
    mode = env(name, default=default).strip().lower()
    if mode not in _JSON_MODES:
        raise ImproperlyConfigured(f"{name} must be json_schema or json_object.")
    return mode


def _https_url(name: str, value: str) -> str:
    value = value.strip().rstrip("/")
    if not value.startswith("https://") or len(value) <= len("https://"):
        raise ImproperlyConfigured(f"{name} must be an https:// URL.")
    return value


MODEL_PROVIDERS = {
    # OpenAI reads OPENAI_API_KEY itself, as in Stage 1.
    "openai": {"kind": "openai", "label": "OpenAI", "key_setting": "OPENAI_API_KEY"},
    "anthropic": {
        "kind": "anthropic", "label": "Anthropic", "key_setting": "ANTHROPIC_API_KEY",
        "api_key": env("ANTHROPIC_API_KEY", default=""),
    },
    "gemini": {
        "kind": "openai_compatible", "label": "Google Gemini", "key_setting": "GEMINI_API_KEY",
        "api_key": env("GEMINI_API_KEY", default=""),
        "base_url": _https_url("GEMINI_BASE_URL", env("GEMINI_BASE_URL", default="https://generativelanguage.googleapis.com/v1beta/openai")),
        "json_mode": _json_mode("GEMINI_JSON_MODE", "json_schema"),
    },
    "groq": {
        "kind": "openai_compatible", "label": "Groq", "key_setting": "GROQ_API_KEY",
        "api_key": env("GROQ_API_KEY", default=""),
        "base_url": _https_url("GROQ_BASE_URL", env("GROQ_BASE_URL", default="https://api.groq.com/openai/v1")),
        "json_mode": _json_mode("GROQ_JSON_MODE", "json_object"),
    },
}
# Any other OpenAI-compatible platform: AI_PROVIDERS=mistral,openrouter and, for each name,
# AI_PROVIDER_<NAME>_BASE_URL, AI_PROVIDER_<NAME>_API_KEY and optionally _JSON_MODE and _LABEL.
for _name in env.list("AI_PROVIDERS", default=[]):
    _name = _name.strip().lower()
    if not _PROVIDER_NAME.match(_name):
        raise ImproperlyConfigured(f"AI_PROVIDERS: '{_name}' is not a valid name (lower-case letters, digits, _).")
    if _name in MODEL_PROVIDERS:
        raise ImproperlyConfigured(f"AI_PROVIDERS: '{_name}' is already a provider.")
    _prefix = f"AI_PROVIDER_{_name.upper()}_"
    _base_url = env(_prefix + "BASE_URL", default="")
    if not _base_url.strip():
        raise ImproperlyConfigured(f"{_prefix}BASE_URL is required for provider '{_name}'.")
    MODEL_PROVIDERS[_name] = {
        "kind": "openai_compatible",
        "label": env(_prefix + "LABEL", default=_name),
        "key_setting": _prefix + "API_KEY",
        "api_key": env(_prefix + "API_KEY", default=""),
        "base_url": _https_url(_prefix + "BASE_URL", _base_url),
        "json_mode": _json_mode(_prefix + "JSON_MODE", "json_schema"),
    }

# Most output tokens one model call may produce (required by Anthropic; a safety cap elsewhere).
AI_MODEL_MAX_OUTPUT_TOKENS = env.int("AI_MODEL_MAX_OUTPUT_TOKENS", default=16000)
if AI_MODEL_MAX_OUTPUT_TOKENS <= 0:
    raise ImproperlyConfigured("AI_MODEL_MAX_OUTPUT_TOKENS must be positive.")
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

# Uploaded requirement files (task 16, docs/SECURITY.md). Stored outside the web root and
# served only through the API after an access check.
# An empty value means the default, never the current directory.
MEDIA_ROOT = env("DJANGO_MEDIA_ROOT", default="").strip() or str(REPO_DIR / "media")
if not os.path.isabs(MEDIA_ROOT):
    raise ImproperlyConfigured("DJANGO_MEDIA_ROOT must be an absolute path.")
REQUIREMENT_FILE_MAX_BYTES = env.int("REQUIREMENT_FILE_MAX_BYTES", default=10 * 1024 * 1024)
REQUIREMENT_FILE_MAX_PAGES = env.int("REQUIREMENT_FILE_MAX_PAGES", default=500)
if REQUIREMENT_FILE_MAX_BYTES <= 0 or REQUIREMENT_FILE_MAX_PAGES <= 0:
    raise ImproperlyConfigured("REQUIREMENT_FILE_MAX_BYTES and REQUIREMENT_FILE_MAX_PAGES must be positive.")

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
