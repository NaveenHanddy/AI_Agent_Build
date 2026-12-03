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
