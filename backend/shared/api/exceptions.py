import logging

from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)

_CODES = {
    exceptions.NotAuthenticated: "UNAUTHENTICATED",
    exceptions.AuthenticationFailed: "UNAUTHENTICATED",
    exceptions.PermissionDenied: "FORBIDDEN",
    exceptions.NotFound: "NOT_FOUND",
    Http404: "NOT_FOUND",
    exceptions.ValidationError: "VALIDATION_ERROR",
    exceptions.ParseError: "BAD_REQUEST",
    exceptions.MethodNotAllowed: "METHOD_NOT_ALLOWED",
    exceptions.UnsupportedMediaType: "UNSUPPORTED_MEDIA_TYPE",
    exceptions.Throttled: "RATE_LIMITED",
}


def _flatten(detail, prefix=""):
    """Turn DRF's nested error detail into [{"field", "message"}, ...]."""
    if isinstance(detail, dict):
        out = []
        for key, value in detail.items():
            out += _flatten(value, f"{prefix}.{key}" if prefix else str(key))
        return out
    if isinstance(detail, list):
        out = []
        for item in detail:
            out += _flatten(item, prefix)
        return out
    return [{"field": prefix, "message": str(detail)}]


def _error(request, code, message, status_code, field_errors=()):
    body = {
        "error": {
            "code": code,
            "message": message,
            "request_id": getattr(request, "request_id", None),
            "field_errors": list(field_errors),
        }
    }
    return Response(body, status=status_code)


def api_exception_handler(exc, context):
    request = context.get("request")
    response = drf_exception_handler(exc, context)

    if response is None:
        logger.exception(
            "Unhandled API error", extra={"request_id": getattr(request, "request_id", None)}
        )
        return _error(
            request,
            "INTERNAL_ERROR",
            "An unexpected error occurred.",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = next((c for cls, c in _CODES.items() if isinstance(exc, cls)), "ERROR")
    if isinstance(exc, exceptions.ValidationError):
        return _error(
            request,
            code,
            "The request was invalid.",
            response.status_code,
            _flatten(exc.detail),
        )
    message = "Not found." if isinstance(exc, Http404) else str(getattr(exc, "detail", exc))
    return _error(request, code, message, response.status_code)
