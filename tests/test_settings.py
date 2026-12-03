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
