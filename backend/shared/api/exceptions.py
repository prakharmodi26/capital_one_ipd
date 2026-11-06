import logging

from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


class PayloadTooLarge(exceptions.APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "The uploaded file is too large."
    default_code = "payload_too_large"


class ModelServiceError(exceptions.APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "The model could not complete this test. Please try again."


class ModelBusyError(exceptions.APIException):
    """503: every model-call slot stayed taken for the whole wait (shared/model_cap.py)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The model is busy with other requests. Please try again in a moment."
    wait = 5  # sent as Retry-After, in seconds


class StorageServiceError(exceptions.APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "File storage is unavailable. Please try again."


class ModelBudgetError(exceptions.APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = (
        "This test is too long for the model. Shorten the guideline, "
        "or run a new test to start a shorter chat."
    )


class InvalidAnswerCard(exceptions.ValidationError):
    """422: the answer card is missing, breaks the card contract, or belongs to other text."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY


class Conflict(exceptions.APIException):
    """409 with a domain-specific error code, e.g. Conflict("GUIDELINE_CONFLICT", "...")."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The resource changed since it was loaded."
    default_code = "conflict"

    def __init__(self, code, detail=None):
        super().__init__(detail=detail)
        self.error_code = code


class InvalidCredentials(exceptions.AuthenticationFailed):
    default_detail = "Invalid email or password."


_CODES = {
    InvalidAnswerCard: "INVALID_ANSWER_CARD",
    ModelServiceError: "MODEL_UNAVAILABLE",
    ModelBusyError: "MODEL_BUSY",
    StorageServiceError: "STORAGE_UNAVAILABLE",
    ModelBudgetError: "MODEL_INPUT_TOO_LONG",
    InvalidCredentials: "INVALID_CREDENTIALS",
    PayloadTooLarge: "PAYLOAD_TOO_LARGE",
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

    if isinstance(exc, Conflict):
        return _error(request, exc.error_code, str(exc.detail), response.status_code)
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
    result = _error(request, code, message, response.status_code)
    if "Retry-After" in response:  # set by DRF for Throttled; keep it on our envelope
        result["Retry-After"] = response["Retry-After"]
    return result
