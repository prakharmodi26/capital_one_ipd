import json

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from modules.accounts.models import AccessRequest, User

MAX_PREFERENCES_JSON_CHARS = 5000


class UserSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    username = serializers.CharField()
    role = serializers.ChoiceField(choices=User.Role.choices)
    status = serializers.ChoiceField(choices=User.Status.choices)
    created_at = serializers.DateTimeField()
    deactivated_at = serializers.DateTimeField(allow_null=True)


class MeSerializer(UserSerializer):
    """A person's own record: the public fields plus their profile."""

    name = serializers.CharField()
    team = serializers.CharField()
    preferences = serializers.DictField()


class MeUpdateSerializer(serializers.Serializer):
    """Profile fields a person may change on themselves. Role and status are not here."""

    name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    team = serializers.CharField(max_length=100, allow_blank=True, required=False)
    preferences = serializers.DictField(required=False)

    def validate_preferences(self, value):
        if len(json.dumps(value)) > MAX_PREFERENCES_JSON_CHARS:
            raise serializers.ValidationError("Preferences are too large.")
        return value


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class SessionSerializer(serializers.Serializer):
    user = UserSerializer()


class UserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(write_only=True, min_length=10, trim_whitespace=False)
    role = serializers.ChoiceField(choices=User.Role.choices, default=User.Role.USER)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("This username is taken.")
        return value

    def validate_password(self, value):
        _check_password(value)
        return value


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, min_length=10, trim_whitespace=False)

    def validate_password(self, value):
        _check_password(value)
        return value


def _check_password(value):
    """Run Django's password rules (common passwords, all digits, ...)."""
    try:
        validate_password(value)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages)) from exc


class UserUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)
    status = serializers.ChoiceField(choices=User.Status.choices, required=False)


class AccessRequestCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(write_only=True, min_length=10, trim_whitespace=False)
    reason = serializers.CharField(max_length=500)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "An account with this email already exists. Ask an admin to reset your password."
            )
        pending = AccessRequest.objects.filter(
            email__iexact=value, status=AccessRequest.Status.PENDING
        )
        if pending.exists():
            raise serializers.ValidationError(
                "A request for this email is already waiting for an admin."
            )
        return value

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("This username is taken.")
        return value

    def validate_password(self, value):
        _check_password(value)
        return value


class AccessRequestSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    username = serializers.CharField()
    reason = serializers.CharField()
    status = serializers.ChoiceField(choices=AccessRequest.Status.choices)
    created_at = serializers.DateTimeField()
    decided_at = serializers.DateTimeField(allow_null=True)
