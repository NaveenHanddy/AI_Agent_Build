"""Root Django Ninja API, mounted at /api.

All errors use the shape {"error": {"code": "...", "message": "..."}} (docs/API.md).
"""
import logging

from django.db import DatabaseError, connection
from django.http import Http404, HttpRequest, HttpResponse
from django.http.multipartparser import MultiPartParserError
from ninja import NinjaAPI, Schema, Status
from ninja.errors import AuthenticationError, HttpError, ValidationError
from ninja.security import django_auth

from accounts.api import router as auth_router
from agents.api import router as agents_router
from audit.api import router as audit_router
from config.middleware import error_code_for
from config.schemas import ErrorOut
from context.api import router as context_router
from designs.api import router as designs_router
from projects.api import router as projects_router
from requirements.api import router as requirements_router
from workflows.api import router as workflows_router

logger = logging.getLogger(__name__)

# Session auth is the default: every endpoint requires a login unless it sets auth=None.
api = NinjaAPI(title="AI Software Development Platform", version="1.0.0", auth=django_auth)


class HealthOut(Schema):
    status: str
    database: str


def error_response(request: HttpRequest, status: int, code: str, message: str) -> HttpResponse:
    return api.create_response(
        request, {"error": {"code": code, "message": message}}, status=status
    )


@api.exception_handler(ValidationError)
def on_validation_error(request, exc):
    return error_response(request, 422, "validation_error", "The request data is invalid.")


@api.exception_handler(AuthenticationError)
def on_authentication_error(request, exc):
    return error_response(request, 401, "unauthorized", "Authentication required.")


@api.exception_handler(HttpError)
def on_http_error(request, exc: HttpError):
    code = getattr(exc, "code", None) or error_code_for(exc.status_code)
    return error_response(request, exc.status_code, code, str(exc))


@api.exception_handler(MultiPartParserError)
def on_bad_multipart(request, exc):
    return error_response(request, 400, "bad_request", "The upload could not be read. Send it as multipart form data.")


@api.exception_handler(Http404)
def on_not_found(request, exc):
    return error_response(request, 404, "not_found", "Not found.")


@api.exception_handler(Exception)
def on_unexpected_error(request, exc):
    logger.exception("Unhandled API error")
    return error_response(request, 500, "internal_error", "An unexpected error occurred.")


@api.get("/health", response={200: HealthOut, 503: ErrorOut}, auth=None, tags=["system"])
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("Health check: database unavailable")
        return Status(503, {"error": {"code": "database_unavailable", "message": "Database is unavailable."}})
    return Status(200, {"status": "ok", "database": "ok"})


api.add_router("/auth", auth_router)
api.add_router("/projects", projects_router)
api.add_router("", requirements_router)
api.add_router("", agents_router)
api.add_router("", audit_router)
api.add_router("", context_router)
api.add_router("", workflows_router)
api.add_router("", designs_router)
