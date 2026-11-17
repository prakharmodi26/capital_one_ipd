"""Who may call which endpoint, checked against every route in the URLconf.

PERMISSIONS is the single list of decisions. A new route that is missing from it
fails test_every_route_has_a_permission_decision, so nobody ships an endpoint
without choosing who can use it.
"""

from uuid import uuid4

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver

from modules.accounts import services
from modules.accounts.models import User

pytestmark = pytest.mark.django_db
API = "api/v1/"

PUBLIC = "public"  # no sign-in needed
USER = "user"  # any signed-in, active user
ADMIN = "admin"  # signed-in, active admin only

PERMISSIONS = {
    ("GET", "health"): PUBLIC,
    ("GET", "ready"): PUBLIC,
    ("POST", "auth/login"): PUBLIC,
    ("POST", "auth/logout"): USER,
    ("GET", "auth/session"): USER,
    ("GET", "me"): USER,
    ("PATCH", "me"): USER,
    ("POST", "me/password"): USER,
    ("GET", "users"): USER,
    ("POST", "users"): ADMIN,
    ("PATCH", "users/<uuid:user_id>"): ADMIN,
    ("POST", "users/<uuid:user_id>/password-reset"): ADMIN,
    ("GET", "access-requests"): ADMIN,
    ("POST", "access-requests"): PUBLIC,
    ("POST", "access-requests/<uuid:request_id>/approve"): ADMIN,
    ("POST", "access-requests/<uuid:request_id>/reject"): ADMIN,
    ("GET", "guidelines/active"): USER,
    ("GET", "guidelines/versions"): USER,
    ("POST", "guidelines/versions"): ADMIN,
    ("GET", "guidelines/versions/<uuid:version_id>"): USER,
    ("POST", "guidelines/versions/<uuid:version_id>/activate"): ADMIN,
    ("POST", "guidelines/tests"): ADMIN,
    ("POST", "guidelines/tests/messages"): ADMIN,
    ("GET", "submissions"): USER,
    ("POST", "submissions"): USER,
    ("GET", "submissions/<uuid:submission_id>"): USER,
    ("GET", "submissions/<uuid:submission_id>/runs"): USER,
    ("GET", "submissions/<uuid:submission_id>/download"): USER,
    ("GET", "submissions/<uuid:submission_id>/thumbnail"): USER,
    ("GET", "history"): USER,
    ("GET", "analysis-runs/<uuid:run_id>"): USER,
    ("GET", "analysis-runs/<uuid:run_id>/status"): USER,
    ("GET", "analysis-runs/<uuid:run_id>/attempts"): USER,
    ("POST", "analysis-runs/<uuid:run_id>/retry"): USER,  # the uploader or an admin, checked inside
    ("GET", "batches"): USER,
    ("POST", "batches"): USER,
    ("GET", "batches/<uuid:batch_id>"): USER,
    ("GET", "batches/<uuid:batch_id>/photos"): USER,
    # The four batch actions need the creator or an admin: checked inside, see test_batches.py.
    ("POST", "batches/<uuid:batch_id>/uploads"): USER,
    ("POST", "batches/<uuid:batch_id>/start"): USER,
    ("POST", "batches/<uuid:batch_id>/cancel"): USER,
    ("POST", "batches/<uuid:batch_id>/retry-failures"): USER,
    ("POST", "guidelines/answer-cards"): ADMIN,
    ("GET", "guidelines/answer-cards/<uuid:generation_id>"): ADMIN,
    ("GET", "audit-events"): ADMIN,
}

HTTP_METHODS = ("get", "post", "put", "patch", "delete")


def api_routes(patterns=None, prefix=""):
    """Yield (METHOD, route, view class) for every handler under /api/v1/."""
    for pattern in patterns if patterns is not None else get_resolver().url_patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from api_routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern) and route.startswith(API):
            view_class = getattr(pattern.callback, "view_class", None)
            if view_class is None:  # a plain function view, such as health
                yield "GET", route.removeprefix(API), pattern.callback
                continue
            for method in HTTP_METHODS:
                if hasattr(view_class, method):
                    yield method.upper(), route.removeprefix(API), view_class


def fill(route):
    parts = route.split("/")
    return "/".join(str(uuid4()) if p.startswith("<uuid:") else p for p in parts)


def call(client, method, route):
    return getattr(client, method.lower())(
        f"/{API}{fill(route)}", data={}, content_type="application/json"
    )


@pytest.fixture
def user_client():
    user = User.objects.create_user("user@example.com", "plain-user", "password")
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def admin_client():
    admin = User.objects.create_user("admin@example.com", "boss", "password", role=User.Role.ADMIN)
    client = Client()
    client.force_login(admin)
    return client


def test_every_route_has_a_permission_decision():
    found = {(method, route) for method, route, _ in api_routes()}
    assert found == set(PERMISSIONS), (
        f"routes without a decision: {sorted(found - set(PERMISSIONS))}; "
        f"decisions for routes that no longer exist: {sorted(set(PERMISSIONS) - found)}"
    )


@pytest.mark.parametrize(("method", "route"), sorted(PERMISSIONS))
def test_anonymous_requests(method, route):
    status = call(Client(), method, route).status_code
    if PERMISSIONS[method, route] == PUBLIC:
        assert status not in (401, 403)
    else:
        assert status == 401


@pytest.mark.parametrize(("method", "route"), sorted(PERMISSIONS))
def test_normal_user_requests(user_client, method, route):
    response = call(user_client, method, route)
    if PERMISSIONS[method, route] == ADMIN:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"
    else:
        assert response.status_code not in (401, 403)


@pytest.mark.parametrize(("method", "route"), sorted(PERMISSIONS))
def test_admin_requests(admin_client, method, route):
    assert call(admin_client, method, route).status_code not in (401, 403)


def test_a_deactivated_user_is_refused_even_with_a_surviving_session(user_client):
    User.objects.filter(email="user@example.com").update(status=User.Status.DEACTIVATED)
    assert user_client.get(f"/{API}guidelines/active").status_code == 401


def test_a_demoted_admin_loses_admin_rights_immediately(admin_client):
    other = User.objects.create_user("other@example.com", "other-admin", "x", role=User.Role.ADMIN)
    admin = User.objects.get(email="admin@example.com")
    services.update_user(admin.pk, role=User.Role.USER)
    assert admin_client.get(f"/{API}access-requests").status_code == 403
    assert other.is_admin
