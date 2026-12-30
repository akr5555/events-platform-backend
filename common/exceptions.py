"""Every error response has the shape {"detail": "message", "code": "error_code"}."""

from django.http import JsonResponse
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state."
    default_code = "conflict"


def _flatten(detail, prefix=""):
    """Turn DRF's nested validation errors into a list of readable messages."""
    if isinstance(detail, dict):
        messages = []
        for field, value in detail.items():
            name = "" if field == "non_field_errors" else str(field)
            path = ".".join(part for part in (prefix, name) if part)
            messages += _flatten(value, path)
        return messages
    if isinstance(detail, list):
        return [message for item in detail for message in _flatten(item, prefix)]
    return [f"{prefix}: {detail}" if prefix else str(detail)]


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        body = {"detail": " ".join(_flatten(exc.detail)), "code": "validation_error"}
    else:
        # Http404 and PermissionDenied from Django are converted by DRF, so the
        # response data is the only place their detail is always available.
        detail = response.data["detail"]
        # simplejwt nests its own {"detail", "code"} dictionary.
        code = response.data.get("code") or getattr(detail, "code", "error")
        body = {"detail": str(detail), "code": str(code)}
    response.data = body
    return response


def not_found(request, exception):
    return JsonResponse({"detail": "Not found.", "code": "not_found"}, status=404)


def server_error(request):
    return JsonResponse(
        {"detail": "Internal server error.", "code": "server_error"}, status=500
    )
