import runpy
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

SETTINGS_FILE = Path(__file__).resolve().parent.parent / "backend" / "config" / "settings.py"


def _load_settings(monkeypatch, tmp_path, **env):
    monkeypatch.setenv("DJANGO_ENV_FILE", str(tmp_path / "missing.env"))
    for name in ("DJANGO_SECRET_KEY", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return runpy.run_path(str(SETTINGS_FILE))


def test_missing_secret_key_fails(monkeypatch, tmp_path):
    with pytest.raises(ImproperlyConfigured):
        _load_settings(monkeypatch, tmp_path, DATABASE_URL="postgres://u:p@localhost:5432/db")


def test_empty_secret_key_fails(monkeypatch, tmp_path):
    with pytest.raises(ImproperlyConfigured):
        _load_settings(
            monkeypatch,
            tmp_path,
            DJANGO_SECRET_KEY="",
            DATABASE_URL="postgres://u:p@localhost:5432/db",
        )


def test_settings_come_from_environment(monkeypatch, tmp_path):
    settings = _load_settings(
        monkeypatch,
        tmp_path,
        DJANGO_SECRET_KEY="test-key",
        DJANGO_DEBUG="false",
        DJANGO_ALLOWED_HOSTS="example.com,api.example.com",
        DATABASE_URL="postgres://u:p@db.internal:5433/platform",
    )

    assert settings["SECRET_KEY"] == "test-key"
    assert settings["DEBUG"] is False
    assert settings["ALLOWED_HOSTS"] == ["example.com", "api.example.com"]
    db = settings["DATABASES"]["default"]
    assert db["NAME"] == "platform"
    assert db["HOST"] == "db.internal"
    assert db["PORT"] == 5433
    assert settings["SESSION_COOKIE_SECURE"] is True
    assert settings["CSRF_COOKIE_SECURE"] is True


def test_debug_defaults_to_off(monkeypatch, tmp_path):
    settings = _load_settings(
        monkeypatch,
        tmp_path,
        DJANGO_SECRET_KEY="test-key",
        DATABASE_URL="postgres://u:p@localhost:5432/db",
    )

    assert settings["DEBUG"] is False


PROXY_VARS = (
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "DJANGO_BEHIND_HTTPS_PROXY",
    "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SECURE_HSTS_SECONDS",
    "DJANGO_STATIC_ROOT",
)
BASE_ENV = {"DJANGO_SECRET_KEY": "test-key", "DATABASE_URL": "postgres://u:p@localhost:5432/db"}


def test_https_proxy_settings_are_off_by_default(monkeypatch, tmp_path):
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)
    settings = _load_settings(monkeypatch, tmp_path, **BASE_ENV)

    assert settings["CSRF_TRUSTED_ORIGINS"] == []
    assert "SECURE_PROXY_SSL_HEADER" not in settings
    assert settings["SECURE_SSL_REDIRECT"] is False
    assert settings["SECURE_HSTS_SECONDS"] == 0
    assert settings["STATIC_ROOT"].endswith("staticfiles")


def test_https_proxy_settings_come_from_environment(monkeypatch, tmp_path):
    settings = _load_settings(
        monkeypatch,
        tmp_path,
        **BASE_ENV,
        DJANGO_CSRF_TRUSTED_ORIGINS="https://ai.example.com",
        DJANGO_BEHIND_HTTPS_PROXY="true",
        DJANGO_SECURE_SSL_REDIRECT="true",
        DJANGO_SECURE_HSTS_SECONDS="3600",
        DJANGO_STATIC_ROOT="/srv/ai/static",
    )

    assert settings["CSRF_TRUSTED_ORIGINS"] == ["https://ai.example.com"]
    assert settings["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")
    assert settings["SECURE_SSL_REDIRECT"] is True
    assert settings["SECURE_HSTS_SECONDS"] == 3600
    assert settings["STATIC_ROOT"] == "/srv/ai/static"


def test_negative_hsts_fails(monkeypatch, tmp_path):
    with pytest.raises(ImproperlyConfigured):
        _load_settings(monkeypatch, tmp_path, **BASE_ENV, DJANGO_SECURE_HSTS_SECONDS="-1")


def test_errors_are_logged_to_stderr_with_debug_off(monkeypatch, tmp_path):
    monkeypatch.delenv("DJANGO_LOG_LEVEL", raising=False)
    settings = _load_settings(monkeypatch, tmp_path, **BASE_ENV, DJANGO_DEBUG="false")

    logging = settings["LOGGING"]
    assert logging["root"] == {"handlers": ["console"], "level": "WARNING"}
    assert logging["handlers"]["console"]["class"] == "logging.StreamHandler"
    assert "filters" not in logging["handlers"]["console"]
