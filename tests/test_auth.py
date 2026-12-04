import pytest
from django.conf import settings
from django.contrib.auth import get_user_model

from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db

User = get_user_model()


def post(client, path, data=None, token=None):
    headers = {"X-CSRFToken": token} if token else {}
    return client.post(path, data or {}, content_type="application/json", headers=headers)


def register(client, token, **overrides):
    data = {"username": "bob", "email": "bob@example.com", "password": PASSWORD, **overrides}
    return post(client, "/api/auth/register", data, token)


def login(client, token, login="alice", password=PASSWORD):
    return post(client, "/api/auth/login", {"login": login, "password": password}, token)


def session_user_id(client):
    return client.session.get("_auth_user_id")


# --- CSRF ---------------------------------------------------------------------------


def test_csrf_endpoint_sets_cookie(client):
    response = client.get("/api/auth/csrf")

    assert response.status_code == 204
    assert "csrftoken" in response.cookies


# --- Register -------------------------------------------------------------------------


def test_register_creates_user_and_logs_in(client, csrf_token):
    response = register(client, csrf_token)

    assert response.status_code == 201
    user = User.objects.get(username="bob")
    assert response.json() == {"id": user.id, "username": "bob", "email": "bob@example.com"}
    assert user.password != PASSWORD and user.check_password(PASSWORD)
    assert session_user_id(client) == str(user.id)
    assert PASSWORD not in response.content.decode()


def test_register_normalises_email(client, csrf_token):
    response = register(client, csrf_token, email="  Bob@Example.COM ")

    assert response.status_code == 201
    assert response.json()["email"] == "bob@example.com"


@pytest.mark.parametrize(
    "overrides",
    [{"username": "ALICE"}, {"email": "Alice@Example.com"}],
    ids=["username", "email"],
)
def test_register_duplicate_is_conflict(client, csrf_token, user, overrides):
    response = register(client, csrf_token, **overrides)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"
    assert User.objects.count() == 1


def test_register_weak_password_is_rejected(client, csrf_token):
    response = register(client, csrf_token, password="password")

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert "too common" in body["error"]["message"]
    assert not User.objects.exists()
    assert session_user_id(client) is None


@pytest.mark.parametrize(
    "overrides",
    [{"username": "bob@home"}, {"username": "bob smith"}, {"email": "not-an-email"}],
    ids=["at-sign", "space", "bad-email"],
)
def test_register_invalid_fields_are_rejected(client, csrf_token, overrides):
    response = register(client, csrf_token, **overrides)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert not User.objects.exists()


def test_register_missing_fields_is_validation_error(client, csrf_token):
    response = post(client, "/api/auth/register", {"username": "bob"}, csrf_token)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_register_without_csrf_is_forbidden(client):
    response = register(client, token=None)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert not User.objects.exists()


# --- Login ----------------------------------------------------------------------------


@pytest.mark.parametrize("identifier", ["alice", "ALICE", "alice@example.com", "Alice@Example.com"])
def test_login_with_username_or_email(client, csrf_token, user, identifier):
    response = login(client, csrf_token, login=identifier)

    assert response.status_code == 200
    assert response.json() == {"id": user.id, "username": "alice", "email": "alice@example.com"}
    assert session_user_id(client) == str(user.id)
    assert settings.SESSION_COOKIE_NAME in response.cookies


def test_login_rotates_session_key(client, csrf_token, user):
    session = client.session
    session["marker"] = "pre-login"
    session.save()
    before = session.session_key

    login(client, csrf_token)

    assert client.session.session_key != before


def test_login_rotates_csrf_token(client, csrf_token, user):
    login(client, csrf_token)

    assert client.cookies["csrftoken"].value != csrf_token


@pytest.mark.parametrize(
    "identifier,password",
    [("alice", "wrong-password"), ("nobody", PASSWORD), ("nobody@example.com", PASSWORD)],
    ids=["wrong-password", "unknown-username", "unknown-email"],
)
def test_login_failures_are_identical(client, csrf_token, user, identifier, password):
    response = login(client, csrf_token, login=identifier, password=password)

    assert response.status_code == 401
    assert response.json() == {
        "error": {"code": "invalid_credentials", "message": "Invalid login or password."}
    }
    assert session_user_id(client) is None


def test_login_inactive_user_is_rejected(client, csrf_token, user):
    user.is_active = False
    user.save()

    response = login(client, csrf_token)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_login_without_csrf_is_forbidden(client, user):
    response = login(client, token=None)

    assert response.status_code == 403
    assert session_user_id(client) is None


# --- Logout ---------------------------------------------------------------------------


def logged_in_token(client, csrf_token):
    login(client, csrf_token)
    return client.cookies["csrftoken"].value


def test_logout_clears_session(client, csrf_token, user):
    token = logged_in_token(client, csrf_token)

    response = post(client, "/api/auth/logout", token=token)

    assert response.status_code == 204
    assert session_user_id(client) is None
    assert client.get("/api/auth/me").status_code == 401


def test_logout_without_csrf_is_forbidden(client, csrf_token, user):
    logged_in_token(client, csrf_token)

    response = post(client, "/api/auth/logout")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert session_user_id(client) == str(user.id)


def test_logout_when_not_logged_in_is_unauthorized(client, csrf_token):
    response = post(client, "/api/auth/logout", token=csrf_token)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


# --- Me -------------------------------------------------------------------------------


def test_me_returns_current_user(client, csrf_token, user):
    login(client, csrf_token)

    response = client.get("/api/auth/me")

    assert response.status_code == 200
    assert response.json() == {"id": user.id, "username": "alice", "email": "alice@example.com"}


def test_me_requires_login(client):
    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "unauthorized", "message": "Authentication required."}}


def test_user_has_timestamps(user):
    assert user.created_at is not None
    assert user.updated_at >= user.created_at


def test_createsuperuser_works_with_the_custom_user(db, monkeypatch):
    """docs/SETUP.md tells admins to run createsuperuser."""
    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", PASSWORD)
    call_command("createsuperuser", interactive=False, username="admin", email="admin@example.com", verbosity=0)

    admin = get_user_model().objects.get(username="admin")
    assert admin.is_superuser and admin.is_staff and admin.check_password(PASSWORD)
