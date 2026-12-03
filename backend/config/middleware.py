"""Give every /api/ error the shape {"error": {"code": "...", "message": "..."}}.

Ninja's own exception handlers cover errors raised inside API views. This middleware
covers the rest: unmatched paths (404), wrong methods (405), CSRF failures (403) and
any other non-JSON error response produced by Django for an /api/ request.
"""
from http import HTTPStatus

from django.http import JsonResponse

ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "unavailable",
}

MESSAGES = {
    403: "You do not have permission to perform this action.",
    404: "Not found.",
    405: "Method not allowed.",
    500: "An unexpected error occurred.",
}


def error_code_for(status: int) -> str:
    return ERROR_CODES.get(status, "error")


def error_message_for(status: int) -> str:
    if status in MESSAGES:
        return MESSAGES[status]
    try:
        return HTTPStatus(status).phrase + "."
    except ValueError:
        return "Request failed."


class ApiErrorShapeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.path.startswith("/api/")
            and response.status_code >= 400
            and not response.get("Content-Type", "").startswith("application/json")
        ):
            status = response.status_code
            shaped = JsonResponse(
                {"error": {"code": error_code_for(status), "message": error_message_for(status)}},
                status=status,
            )
            if response.has_header("Allow"):
                shaped["Allow"] = response["Allow"]
            return shaped
        return response
