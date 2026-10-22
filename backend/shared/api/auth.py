"""Session authentication against the real User table.

Django's session framework identifies the user; this subclass only adds the
401 (rather than 403) answer for unauthenticated requests. CSRF is enforced by
DRF's SessionAuthentication for every authenticated, state-changing request.
"""

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import SAFE_METHODS, BasePermission


class ApiSessionAuthentication(SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"  # makes DRF answer 401 instead of 403 when unauthenticated


class CsrfOnlyAuthentication(SessionAuthentication):
    def authenticate(self, request):
        self.enforce_csrf(request)
        return None


class IsAdminRole(BasePermission):
    message = "Administrator access is required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_admin)


class IsAdminRoleForUnsafeMethods(IsAdminRole):
    """Any signed-in user may read; changing anything needs an active admin."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return super().has_permission(request, view)


class ApiSessionAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describe the session cookie in the OpenAPI schema."""

    target_class = "shared.api.auth.ApiSessionAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}
