"""Stub session auth for Sprint 1. Replaced by real Django auth in tier B.

It uses real Django sessions and real CSRF enforcement, so the frontend's
protected-route and CSRF handling written against it keeps working later.
"""

from dataclasses import dataclass
from uuid import UUID

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission

from shared import stubs

SESSION_KEY = "stub_email"


@dataclass(frozen=True)
class StubUser:
    id: UUID
    email: str
    username: str
    role: str

    is_authenticated = True

    @property
    def is_admin(self):
        return self.role == "admin"


def find_account(email):
    return next((u for u in stubs.USERS if u["email"] == email), None)


class StubSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        account = find_account(request._request.session.get(SESSION_KEY))
        if account is None or account["status"] != "active":
            return None
        self.enforce_csrf(request)
        user = StubUser(account["id"], account["email"], account["username"], account["role"])
        return user, None

    def authenticate_header(self, request):
        return "Session"  # makes DRF answer 401 instead of 403 when unauthenticated


class IsAdminRole(BasePermission):
    message = "Administrator access is required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_admin)


class StubSessionAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describe the session cookie in the OpenAPI schema."""

    target_class = "shared.api.stub_auth.StubSessionAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}
