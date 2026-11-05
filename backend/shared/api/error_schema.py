"""OpenAPI description of the error envelope, for endpoints that document their error codes."""

from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers


class FieldErrorSerializer(serializers.Serializer):
    field = serializers.CharField()
    message = serializers.CharField()


class ErrorBodySerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField(help_text="Safe to show to a user.")
    request_id = serializers.CharField(allow_null=True)
    field_errors = FieldErrorSerializer(many=True)


class ErrorResponseSerializer(serializers.Serializer):
    error = ErrorBodySerializer()


def error_response(description):
    """An error entry for `extend_schema(responses=...)`; name the codes in the description."""
    return OpenApiResponse(response=ErrorResponseSerializer, description=description)
