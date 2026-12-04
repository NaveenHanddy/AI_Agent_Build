import pytest
from django.contrib.auth import get_user_model
from django.test import Client

PASSWORD = "Correct-Horse-42!"


@pytest.fixture
def client() -> Client:
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def csrf_token(client) -> str:
    """Fetch a CSRF token the way the frontend does and return it for the X-CSRFToken header."""
    response = client.get("/api/auth/csrf")
    assert response.status_code == 204
    return client.cookies["csrftoken"].value


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(
        username="alice", email="alice@example.com", password=PASSWORD
    )


class ApiClient:
    """A logged-in test client that sends JSON and the CSRF header on unsafe requests."""

    def __init__(self, user=None):
        self.client = Client(enforce_csrf_checks=True)
        if user is not None:
            self.client.force_login(user)
        self.client.get("/api/auth/csrf")

    def _headers(self):
        return {"X-CSRFToken": self.client.cookies["csrftoken"].value}

    def get(self, path, **params):
        return self.client.get(path, params)

    def post(self, path, data=None):
        return self.client.post(
            path, data or {}, content_type="application/json", headers=self._headers()
        )

    def patch(self, path, data=None):
        return self.client.patch(
            path, data or {}, content_type="application/json", headers=self._headers()
        )

    def delete(self, path):
        return self.client.delete(path, headers=self._headers())


@pytest.fixture
def make_user(db):
    def make(username):
        return get_user_model().objects.create_user(
            username=username, email=f"{username}@example.com", password=PASSWORD
        )

    return make


@pytest.fixture
def api_for(db):
    """api_for(user) returns an ApiClient logged in as that user; api_for(None) is anonymous."""
    return ApiClient


@pytest.fixture(autouse=True)
def fake_provider(monkeypatch):
    """Every test gets a provider registry holding only the fake provider: no real model calls."""
    from ai_models import registry
    from ai_models.providers.fake import FakeProvider

    fake = FakeProvider()
    monkeypatch.setattr(registry, "PROVIDERS", {"fake": fake})
    return fake


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Retry backoff never really sleeps in tests; the requested delays are collected here."""
    from ai_models import service

    delays: list[float] = []
    monkeypatch.setattr(service.time, "sleep", delays.append)
    return delays


@pytest.fixture(autouse=True)
def celery_eager():
    """Celery tasks run inline in tests: no Redis or worker needed."""
    from config.celery import app

    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    yield
    app.conf.task_always_eager = False
