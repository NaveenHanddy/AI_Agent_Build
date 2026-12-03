import pytest
from django.db import OperationalError


@pytest.mark.django_db
def test_health_reports_ok(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.django_db
def test_health_reports_database_failure(client, monkeypatch):
    from config import api as api_module

    class BrokenConnection:
        def cursor(self):
            raise OperationalError("connection refused")

    monkeypatch.setattr(api_module, "connection", BrokenConnection())

    response = client.get("/api/health")

    assert response.status_code == 503
    body = response.json()
    assert body == {
        "error": {"code": "database_unavailable", "message": "Database is unavailable."}
    }
    assert "connection refused" not in response.content.decode()


def test_unknown_api_route_uses_error_shape(client):
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not found."}}


def test_wrong_method_uses_error_shape(client):
    response = client.post("/api/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"

